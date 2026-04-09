"""
scraper.pynitesh
----------
MeroShare Playwright automation, rewritten against the REAL DOM.

Key facts confirmed from inspecting the live HTML:
  - Login form is Angular (ng-version 4.4.6). Inputs must receive real
    'input' + 'blur' events or Angular leaves the form ng-invalid and the
    Login button never activates. This was the #1 reason logins silently
    "succeeded" but never navigated.
  - Successful login transitions the URL away from '#/login'. We poll the
    URL instead of guessing at a dashboard selector.
  - The "Apply for Issue" page is at '#/asba' and is the DEFAULT tab — it
    shows new IPOs you can still apply for. ("Current Issue" is a different
    tab showing things already in progress; the old code went there by
    mistake.)
  - Issues render as <div class="company-list"> cards, NOT table rows.
    Each card contains company name, sub group, share-of-type (IPO/FPO/...)
    and a 'isin' span holding the share group ('Ordinary Shares', 'Right
    Share', etc.). The Apply button is <button class="btn-issue">.
  - Application form field IDs: selectBank, selectBranch, appliedKitta,
    crnNumber, transactionPIN. The disclaimer checkbox (#disclaimer) MUST
    be ticked before the 'Proceed' button enables.
"""

import logging

from playwright.async_api import Page, TimeoutError as PlaywrightTimeoutError

import config

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT    = 60_000
NAVIGATION_TIMEOUT = 90_000


# ─────────────────────────────────────────────────────────────────────────────
# Angular-safe field filler
# ─────────────────────────────────────────────────────────────────────────────
async def _ng_fill(page: Page, selector: str, value: str) -> None:
    """
    Fill an Angular form field so the framework actually notices.

    Plain page.fill() sets the value but does NOT always emit the DOM events
    Angular's form-control listens for. We explicitly dispatch 'input' and
    'blur' so ng-pristine flips to ng-dirty and ng-invalid flips to ng-valid.
    """
    el = await page.wait_for_selector(selector, timeout=DEFAULT_TIMEOUT, state="visible")
    await el.click()
    await el.fill("")          # clear first
    await el.type(value, delay=30)  # typing fires native input events
    await el.evaluate(
        "(node) => { "
        "  node.dispatchEvent(new Event('input', {bubbles: true})); "
        "  node.dispatchEvent(new Event('change', {bubbles: true})); "
        "  node.dispatchEvent(new Event('blur', {bubbles: true})); "
        "}"
    )
    await page.wait_for_timeout(200)


async def _screenshot(page: Page, name: str) -> None:
    try:
        await page.screenshot(path=f"debug_{name}.png", full_page=True)
        logger.info("[scraper] Screenshot: debug_%s.png", name)
    except Exception:
        pass


# ─────────────────────────────────────────────────────────────────────────────
# LOGIN
# ─────────────────────────────────────────────────────────────────────────────
async def login(page: Page) -> None:
    """
    Log in to MeroShare by calling the auth API directly via fetch().

    Angular 4's form model does NOT sync from Playwright's select_option or
    type() — clientId stays 0 and sometimes username/password stay empty in
    Angular's internal model. Intercepting the request with route.continue_()
    also hangs. The only reliable approach: bypass the form entirely, call the
    REST API ourselves, store the auth token, and navigate to the dashboard.
    """
    logger.info("[scraper] Opening MeroShare login page...")
    await page.goto(config.MEROSHARE_URL, timeout=NAVIGATION_TIMEOUT, wait_until="domcontentloaded")
    await page.wait_for_timeout(2500)
    logger.info("[scraper] URL: %s", page.url)

    # ── Resolve DP clientId from the dropdown ────────────────────────────────
    logger.info("[scraper] Reading DP dropdown to resolve clientId...")
    await page.wait_for_selector("select", timeout=DEFAULT_TIMEOUT)
    options = await page.eval_on_selector_all(
        "select option",
        "els => els.map(e => ({value: e.value, text: e.textContent.trim()}))"
    )
    logger.info("[scraper] DP options count: %d", len(options))

    target_value = None
    dp_id_str = str(config.DP_ID)
    for opt in options:
        if dp_id_str in opt["text"] or opt["value"] == dp_id_str:
            target_value = opt["value"]
            logger.info("[scraper] Matched DP: %s (value=%s)", opt["text"], opt["value"])
            break

    if not target_value:
        await _screenshot(page, "dp_no_match")
        raise RuntimeError(f"Could not match DP_ID '{config.DP_ID}' in dropdown.")

    client_id = int(target_value)

    # ── Sniff the actual auth endpoint URL by triggering the form ───────────
    # We need to know the exact URL Angular POSTs to. Set up a request listener,
    # fill the form minimally, click login, and capture the URL.
    auth_url_holder = {"url": None}

    async def _capture_auth_url(route):
        auth_url_holder["url"] = route.request.url
        logger.info("[scraper] Captured auth URL: %s", route.request.url)
        logger.info("[scraper] Captured auth body: %s", route.request.post_data)
        # Abort the request — we'll make our own
        await route.abort()

    await page.route("**/api/meroShare/**", _capture_auth_url)

    # Quick-fill the form and click to trigger the request
    await page.select_option("select", value=target_value)
    await page.wait_for_timeout(500)
    # Type into username/password if they exist
    try:
        username_el = await page.wait_for_selector("input#username", timeout=5000, state="visible")
        await username_el.type("x", delay=10)
        await username_el.evaluate(
            "(n) => { n.dispatchEvent(new Event('input',{bubbles:true})); "
            "n.dispatchEvent(new Event('change',{bubbles:true})); "
            "n.dispatchEvent(new Event('blur',{bubbles:true})); }"
        )
    except Exception:
        pass
    try:
        password_el = await page.wait_for_selector("input[type='password']", timeout=5000, state="visible")
        await password_el.type("x", delay=10)
        await password_el.evaluate(
            "(n) => { n.dispatchEvent(new Event('input',{bubbles:true})); "
            "n.dispatchEvent(new Event('change',{bubbles:true})); "
            "n.dispatchEvent(new Event('blur',{bubbles:true})); }"
        )
    except Exception:
        pass
    await page.wait_for_timeout(500)

    # Try clicking login (force-enable if disabled)
    try:
        login_btn = await page.wait_for_selector(
            "button.sign-in, button[type='submit']:has-text('Login'), button:has-text('Login')",
            timeout=5000,
        )
        await login_btn.evaluate("btn => { btn.removeAttribute('disabled'); btn.disabled = false; }")
        await login_btn.click()
        await page.wait_for_timeout(3000)
    except Exception:
        pass

    # Remove the capture route
    await page.unroute("**/api/meroShare/**", _capture_auth_url)

    if auth_url_holder["url"]:
        auth_api_url = auth_url_holder["url"]
        logger.info("[scraper] Using captured auth URL: %s", auth_api_url)
    else:
        # Fallback: try common patterns
        auth_api_url = config.MEROSHARE_URL + "/api/meroShare/auth/"
        logger.warning("[scraper] Could not capture auth URL. Using fallback: %s", auth_api_url)

    # Reload the page to reset form state before our direct API call
    await page.goto(config.MEROSHARE_URL, timeout=NAVIGATION_TIMEOUT, wait_until="domcontentloaded")
    await page.wait_for_timeout(2000)

    # ── Call the auth API directly via Playwright's request context ─────────
    # Using page.evaluate(fetch) hits CORS since the API is on a different
    # domain (webbackend.cdsc.com.np). Playwright's request API works at the
    # network level and bypasses CORS entirely.
    import json as _json
    logger.info("[scraper] Calling auth API directly: %s", auth_api_url)
    payload = {"clientId": client_id, "username": config.USERNAME, "password": config.PASSWORD}
    logger.info("[scraper] Auth payload: clientId=%d username=%s", client_id, config.USERNAME)

    api_resp = await page.request.post(
        auth_api_url,
        data=payload,
        headers={"Content-Type": "application/json"},
    )

    status = api_resp.status
    resp_headers = api_resp.headers
    try:
        resp_body = await api_resp.json()
    except Exception:
        resp_body = await api_resp.text()

    logger.info("[scraper] Auth API response: status=%d", status)
    logger.info("[scraper] Response headers: %s", {k: v for k, v in resp_headers.items() if 'auth' in k.lower() or 'token' in k.lower() or 'set-cookie' in k.lower()})

    if status >= 400:
        await _screenshot(page, "auth_api_failed")
        raise RuntimeError(f"Auth API returned {status}: {resp_body}")

    # ── Store the auth token so Angular recognizes the session ───────────────
    # Check response headers and body for the token
    auth_token = resp_headers.get("authorization", "")
    logger.info("[scraper] Auth token in header: %s", "yes" if auth_token else "no")

    if not auth_token and isinstance(resp_body, dict):
        auth_token = resp_body.get("token") or resp_body.get("accessToken") or resp_body.get("access_token") or ""
        if auth_token:
            logger.info("[scraper] Auth token found in body.")

    if not auth_token:
        # Log everything so we can find where the token is
        logger.info("[scraper] ALL response headers: %s", dict(resp_headers))
        logger.info("[scraper] Response body: %s", resp_body)

    # Store token in localStorage/sessionStorage — Angular apps typically read from here
    await page.evaluate(
        """({token, body, headers}) => {
            // Store the token under every common key Angular apps use
            const keys = ['token', 'access_token', 'accessToken', 'auth_token', 'Authorization'];
            for (const k of keys) {
                if (token) {
                    localStorage.setItem(k, token);
                    sessionStorage.setItem(k, token);
                }
            }
            // Also store the entire response body — some apps read user info from it
            if (body) {
                localStorage.setItem('user', JSON.stringify(body));
                sessionStorage.setItem('user', JSON.stringify(body));
            }
            // Store all headers that look auth-related
            for (const [k, v] of Object.entries(headers)) {
                if (k.toLowerCase().includes('auth') || k.toLowerCase().includes('token')) {
                    localStorage.setItem(k, v);
                }
            }
        }""",
        {"token": auth_token, "body": resp_body if isinstance(resp_body, dict) else None,
         "headers": dict(resp_headers)}
    )
    logger.info("[scraper] Auth data stored in browser storage.")

    # ── Navigate to the dashboard ────────────────────────────────────────────
    logger.info("[scraper] Navigating to dashboard...")
    await page.goto(config.MEROSHARE_URL + "/#/dashboard", timeout=NAVIGATION_TIMEOUT, wait_until="domcontentloaded")
    await page.wait_for_timeout(3000)

    # Verify we're not back on the login page
    if "/login" in page.url:
        await _screenshot(page, "login_no_redirect")
        # Dump storage for debugging
        storage = await page.evaluate(
            "() => ({localStorage: {...localStorage}, sessionStorage: {...sessionStorage}})"
        )
        logger.error("[scraper] Storage after auth: %s", storage)
        raise RuntimeError(
            "Auth API succeeded but dashboard redirected back to login. "
            "Token may not be stored in the right key. Check debug_login_no_redirect.png"
        )

    logger.info("[scraper] Login confirmed. URL is now: %s", page.url)
    await page.wait_for_timeout(2000)  # let dashboard render


# ─────────────────────────────────────────────────────────────────────────────
# FETCH ACTIVE IPO ISSUES (from #/asba "Apply for Issue" tab)
# ─────────────────────────────────────────────────────────────────────────────
async def get_current_issues(page: Page) -> list[dict]:
    """
    Navigate to My ASBA → "Apply for Issue" and parse the live IPO cards.

    The DOM is: div.company-list cards. We pull company name, sub group,
    share-of-type, and 'isin' span (which actually holds 'Ordinary Shares' /
    'Right Share' / etc — the share GROUP, despite the class name).
    """
    logger.info("[scraper] Navigating to My ASBA...")
    await page.goto("https://meroshare.cdsc.com.np/#/asba",
                    timeout=NAVIGATION_TIMEOUT, wait_until="domcontentloaded")
    await page.wait_for_timeout(3000)
    logger.info("[scraper] URL: %s", page.url)

    # The "Apply for Issue" tab is the default. If we're not on it, click it.
    try:
        apply_tab = await page.query_selector("a.nav-link.active:has-text('Apply for Issue')")
        if not apply_tab:
            tab = await page.query_selector("a.nav-link:has-text('Apply for Issue')")
            if tab:
                await tab.click()
                await page.wait_for_timeout(1500)
    except Exception as exc:
        logger.warning("[scraper] Could not confirm Apply-for-Issue tab: %s", exc)

    # Wait for either issue cards OR an empty-state to render
    try:
        await page.wait_for_selector(
            "div.company-list, .empty-state, .no-data, .no-record",
            timeout=DEFAULT_TIMEOUT,
        )
    except PlaywrightTimeoutError:
        await _screenshot(page, "asba_load_timeout")
        logger.error("[scraper] ASBA page never finished loading.")
        return []

    cards = await page.query_selector_all("div.company-list")
    logger.info("[scraper] Found %d issue card(s).", len(cards))

    issues: list[dict] = []
    for index, card in enumerate(cards):
        try:
            name_el  = await card.query_selector("span[tooltip='Company Name']")
            sub_el   = await card.query_selector("span[tooltip='Sub Group']")
            type_el  = await card.query_selector("span.share-of-type")
            group_el = await card.query_selector("span.isin")

            company_name = (await name_el.inner_text()).strip() if name_el else ""
            sub_group    = (await sub_el.inner_text()).strip() if sub_el else ""
            share_type   = (await type_el.inner_text()).strip() if type_el else ""   # 'IPO' / 'FPO' / 'Right'
            share_group  = (await group_el.inner_text()).strip() if group_el else "" # 'Ordinary Shares' / ...

            # Skip cards that have no Apply button (already-applied or expired)
            apply_btn = await card.query_selector("button.btn-issue")
            if not apply_btn:
                logger.info("[scraper]   [%d] '%s' has no Apply button — skipping.", index, company_name)
                continue

            issues.append({
                "share_id":     f"{company_name}|{sub_group}",  # stable per IPO
                "company_name": company_name,
                "sub_group":    sub_group,
                "share_type":   share_type,    # 'IPO'
                "share_group":  share_group,   # 'Ordinary Shares'
                "row_index":    index,
            })
            logger.info(
                "[scraper]   [%d] %s | %s | %s | %s",
                index, company_name, sub_group, share_type, share_group,
            )
        except Exception as exc:
            logger.warning("[scraper] Failed to parse card %d: %s", index, exc)

    return issues


async def _navigate_back_to_asba(page: Page) -> None:
    """Navigate back to the ASBA issue list, swallowing errors."""
    try:
        await page.goto("https://meroshare.cdsc.com.np/#/asba",
                        timeout=NAVIGATION_TIMEOUT, wait_until="domcontentloaded")
        await page.wait_for_timeout(2000)
    except Exception:
        pass


# ─────────────────────────────────────────────────────────────────────────────
# APPLY FOR ONE IPO
# ─────────────────────────────────────────────────────────────────────────────
async def apply_for_ipo(page: Page, issue: dict) -> dict:
    company_name = issue["company_name"]
    share_id     = issue["share_id"]
    row_index    = issue["row_index"]
    result = {"company_name": company_name, "share_id": share_id,
              "status": "ERROR", "message": ""}

    logger.info("[scraper] Applying for '%s'...", company_name)

    # ── Click the right Apply button ─────────────────────────────────────────
    cards = await page.query_selector_all("div.company-list")
    if row_index >= len(cards):
        result["message"] = f"Card index {row_index} out of range ({len(cards)} cards)."
        await _navigate_back_to_asba(page)
        return result

    apply_btn = await cards[row_index].query_selector("button.btn-issue")
    if not apply_btn:
        result["message"] = "Apply button missing on card."
        await _navigate_back_to_asba(page)
        return result

    await apply_btn.click()
    await page.wait_for_timeout(3000)

    # ── Step 1 of wizard ───────────────────────────────────────────────────
    # Form layout (confirmed from live screenshot):
    #   Bank        — <select> #selectBank
    #   Account No  — <select> #selectAccount (option text contains CRN number)
    #   Branch      — <input> readonly (auto-fills after account selection)
    #   Applied Kitta — <input> #appliedKitta
    #   Amount      — auto-calculated
    #   CRN         — <input> #crnNumber
    #   Disclaimer  — checkbox #disclaimer
    #   [Proceed] button
    try:
        await page.wait_for_selector("#selectBank", timeout=DEFAULT_TIMEOUT)

        # ── Bank ─────────────────────────────────────────────────────────
        bank_options = await page.eval_on_selector_all(
            "#selectBank option",
            "els => els.map(e => ({value: e.value, text: e.textContent.trim()}))"
        )
        real_banks = [o for o in bank_options if o["value"]]
        if not real_banks:
            result["message"] = "No banks available in dropdown."
            await _navigate_back_to_asba(page)
            return result
        await page.select_option("#selectBank", value=real_banks[0]["value"])
        await page.eval_on_selector(
            "#selectBank",
            "el => { "
            "  el.dispatchEvent(new Event('input',  {bubbles: true})); "
            "  el.dispatchEvent(new Event('change', {bubbles: true})); "
            "  el.dispatchEvent(new Event('blur',   {bubbles: true})); "
            "}"
        )
        logger.info("[scraper] Selected bank: %s", real_banks[0]["text"])
        await page.wait_for_timeout(2000)

        # ── Account Number (select dropdown — pick option matching CRN) ──
        # Dump all selects and inputs on the form to find the right IDs
        form_elements = await page.evaluate(
            """() => {
                const selects = [...document.querySelectorAll('select')].map(e => ({
                    tag: 'select', id: e.id, name: e.name, className: e.className,
                    optionCount: e.options.length
                }));
                const inputs = [...document.querySelectorAll('input:not([type=hidden])')].map(e => ({
                    tag: 'input', id: e.id, name: e.name, type: e.type,
                    placeholder: e.placeholder, value: e.value,
                    readonly: e.readOnly, disabled: e.disabled
                }));
                return {selects, inputs};
            }"""
        )
        logger.info("[scraper] Form selects: %s", form_elements.get("selects"))
        logger.info("[scraper] Form inputs: %s", form_elements.get("inputs"))

        # Find the account number select — try common IDs, then fall back to
        # any select that isn't the bank select
        acct_select = None
        for sel_id in ["#selectAccount", "#accountNumber", "#selectAccountNumber",
                       "#account", "#bankAccount"]:
            acct_select = await page.query_selector(sel_id)
            if acct_select:
                logger.info("[scraper] Found account select: %s", sel_id)
                break
        if not acct_select:
            # Find any <select> on the page that isn't #selectBank
            all_selects = await page.query_selector_all("select")
            for s in all_selects:
                s_id = await s.get_attribute("id")
                if s_id and s_id != "selectBank":
                    acct_select = s
                    logger.info("[scraper] Found account select by exclusion: #%s", s_id)
                    break
        if acct_select:
            acct_id = await acct_select.get_attribute("id") or ""
            acct_sel_css = f"#{acct_id}" if acct_id else "select:not(#selectBank)"
            acct_opts = await acct_select.evaluate(
                "el => [...el.options].map(e => ({value: e.value, text: e.textContent.trim()}))"
            )
            logger.info("[scraper] Account options (%s): %s", acct_sel_css, acct_opts)
            # Find the option containing our CRN number
            target_acct = None
            for ao in acct_opts:
                if config.CRN_NUMBER in ao["text"] or config.CRN_NUMBER in ao["value"]:
                    target_acct = ao
                    break
            # Fallback: first real option
            if not target_acct:
                real_accts = [o for o in acct_opts if o["value"]]
                if real_accts:
                    target_acct = real_accts[0]
            if target_acct:
                await acct_select.select_option(value=target_acct["value"])
                await acct_select.evaluate(
                    "el => { "
                    "  el.dispatchEvent(new Event('input',  {bubbles: true})); "
                    "  el.dispatchEvent(new Event('change', {bubbles: true})); "
                    "  el.dispatchEvent(new Event('blur',   {bubbles: true})); "
                    "}"
                )
                logger.info("[scraper] Selected account: %s", target_acct["text"])
                await page.wait_for_timeout(1500)  # branch auto-fills after this
            else:
                logger.warning("[scraper] No account options found.")
        else:
            logger.info("[scraper] No #selectAccount element found.")

        # ── Branch — may auto-fill from account, or need manual entry ────
        branch_el = await page.query_selector("#selectBranch")
        if branch_el:
            branch_val = await branch_el.input_value()
            is_readonly = await branch_el.get_attribute("readonly")
            logger.info("[scraper] Branch: value=%r readonly=%s", branch_val, is_readonly)
            if not branch_val and not is_readonly:
                # Fill with the configured branch name
                import os
                branch_name = os.environ.get("BRANCH", "Kumari Bank Ltd.-Golfutar Branch")
                await _ng_fill(page, "#selectBranch", branch_name)
                logger.info("[scraper] Filled branch: %s", branch_name)

        # ── Applied Kitta ────────────────────────────────────────────────
        await _ng_fill(page, "#appliedKitta", str(config.APPLIED_KITTA))

        # ── CRN ─────────────────────────────────────────────────────────
        await _ng_fill(page, "#crnNumber", config.CRN_NUMBER)

        # ── Disclaimer checkbox ──────────────────────────────────────────
        disclaimer = await page.query_selector("#disclaimer")
        if disclaimer:
            is_checked = await disclaimer.is_checked()
            if not is_checked:
                await disclaimer.click()
                await disclaimer.evaluate(
                    "(el) => { "
                    "  el.dispatchEvent(new Event('input',  {bubbles: true})); "
                    "  el.dispatchEvent(new Event('change', {bubbles: true})); "
                    "  el.dispatchEvent(new Event('blur',   {bubbles: true})); "
                    "}"
                )
                await page.wait_for_timeout(500)
            logger.info("[scraper] Disclaimer checked: %s", await disclaimer.is_checked())

        # ── Proceed ──────────────────────────────────────────────────────
        await page.wait_for_timeout(1000)
        await _screenshot(page, f"before_proceed_{row_index}")
        proceed_btn = await page.wait_for_selector(
            "button:has-text('Proceed')", timeout=DEFAULT_TIMEOUT
        )
        is_disabled = await proceed_btn.get_attribute("disabled")
        if is_disabled is not None:
            logger.warning("[scraper] Proceed button disabled — force-enabling.")
            await proceed_btn.evaluate("btn => { btn.removeAttribute('disabled'); btn.disabled = false; }")
            await page.wait_for_timeout(300)

        await proceed_btn.click()
        await page.wait_for_timeout(2500)

    except PlaywrightTimeoutError as exc:
        await _screenshot(page, f"step1_fail_{row_index}")
        result["message"] = f"Step 1 form failed: {exc}"
        await _navigate_back_to_asba(page)
        return result

    # ── Step 2 of wizard: transaction PIN + Apply ────────────────────────────
    try:
        await page.wait_for_selector("#transactionPIN", timeout=DEFAULT_TIMEOUT)
        await _ng_fill(page, "#transactionPIN", config.TRANSACTION_PIN)

        apply_final = await page.wait_for_selector(
            "button[type='submit']:has-text('Apply')", timeout=DEFAULT_TIMEOUT
        )
        is_disabled = await apply_final.get_attribute("disabled")
        if is_disabled is not None:
            await _screenshot(page, f"final_apply_disabled_{row_index}")
            result["message"] = "Final Apply button disabled — PIN not accepted."
            await _navigate_back_to_asba(page)
            return result

        await apply_final.click()
        await page.wait_for_timeout(4000)

    except PlaywrightTimeoutError as exc:
        await _screenshot(page, f"step2_fail_{row_index}")
        result["message"] = f"Step 2 PIN failed: {exc}"
        await _navigate_back_to_asba(page)
        return result

    # ── Read result from modal, toast, or alert ────────────────────────────
    # MeroShare uses various notification styles: sweetalert modals, Bootstrap
    # toasts, and custom alert banners. Check all of them.
    msg = ""
    result_selectors = [
        ".swal2-title",
        ".alert-success",
        ".alert-danger",
        ".toast-message",
        ".toast-body",
        ".toast",
        "#toast-container",
        ".ngx-toastr",
        "[class*='toast']",
        "[class*='success']",
        "[class*='error']",
    ]
    try:
        for sel in result_selectors:
            els = await page.query_selector_all(sel)
            for el in els:
                if await el.is_visible():
                    text = (await el.inner_text()).strip()
                    if text and len(text) > 3:
                        msg = text
                        logger.info("[scraper] Result message found via '%s': %s", sel, msg)
                        break
            if msg:
                break
        # If no toast/modal found, check for any visible text containing success/error keywords
        if not msg:
            page_text = await page.evaluate(
                """() => {
                    const els = document.querySelectorAll('div, span, p, h1, h2, h3');
                    for (const el of els) {
                        const t = el.textContent.trim().toLowerCase();
                        if ((t.includes('success') || t.includes('applied') || t.includes('error')
                             || t.includes('wrong') || t.includes('already'))
                            && el.offsetParent !== null && t.length < 200) {
                            return el.textContent.trim();
                        }
                    }
                    return '';
                }"""
            )
            if page_text:
                msg = page_text
                logger.info("[scraper] Result from page scan: %s", msg)
    except Exception as exc:
        logger.warning("[scraper] Error reading result: %s", exc)

    await _screenshot(page, f"result_{row_index}")
    result = _classify(result, msg)

    # Dismiss modal and return to ASBA list
    try:
        ok = await page.query_selector(".swal2-confirm, button:has-text('OK')")
        if ok and await ok.is_visible():
            await ok.click()
            await page.wait_for_timeout(1000)
    except Exception:
        pass

    try:
        await page.goto("https://meroshare.cdsc.com.np/#/asba",
                        timeout=NAVIGATION_TIMEOUT, wait_until="domcontentloaded")
        await page.wait_for_timeout(2000)
    except Exception:
        pass

    logger.info("[scraper] '%s' -> %s: %s", company_name, result["status"], result["message"])
    return result


def _classify(result: dict, message: str) -> dict:
    result["message"] = message or "No response message from MeroShare."
    m = (message or "").lower()
    if not message:
        result["status"] = "ERROR"
    elif any(k in m for k in ["success", "applied successfully", "application received"]):
        result["status"] = "SUCCESS"
    elif any(k in m for k in ["already applied", "duplicate", "already submitted"]):
        result["status"] = "ALREADY_APPLIED"
    elif "crn" in m:
        result["status"] = "INVALID_CRN"
    elif "pin" in m:
        result["status"] = "INVALID_PIN"
    else:
        result["status"] = "ERROR"
    return result
