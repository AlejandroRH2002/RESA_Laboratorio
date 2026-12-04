"""Optional browser acceptance test. Reads Compose JSON from stdin."""
import json
import os
import re
import sys
from urllib.request import Request, urlopen

from playwright.sync_api import expect, sync_playwright

config = json.load(sys.stdin)["services"]
admin = config["grafana"]["environment"]
grafana_port = config["grafana"]["ports"][0]["published"]
api_port = config["mock-api"]["ports"][0]["published"]
grafana_url = os.environ.get("GRAFANA_TEST_URL", f"http://127.0.0.1:{grafana_port}")
api_url = os.environ.get("MOCK_API_URL", f"http://127.0.0.1:{api_port}")
key = config["mock-api"]["environment"]["MOCK_API_KEY"]


def scenario(name):
    with urlopen(Request(f"{api_url}/simulation/{name}", method="POST", headers={"X-API-Key": key}), timeout=5):
        pass


def status(page, label):
    expect(page.locator(".ospf-status").get_by_text(label, exact=True)).to_be_visible(timeout=20_000)


def link(page, bandwidth, state):
    return page.get_by_role("button", name=re.compile(fr"{bandwidth} Gbps · .* · {state}$"))


scenario("normal")
try:
    with sync_playwright() as playwright:
        browser = (playwright.chromium.connect_over_cdp(os.environ["OSPF_TEST_CDP"])
                   if os.environ.get("OSPF_TEST_CDP") else playwright.chromium.launch())
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
        page.on("requestfailed", lambda request: errors.append(f"{request.url}: {request.failure}"))
        page.on("response", lambda response: errors.append(f"HTTP {response.status} {response.url}") if response.status >= 400 else None)
        login = page.request.post(f"{grafana_url}/login", data={
            "user": admin["GF_SECURITY_ADMIN_USER"],
            "password": admin["GF_SECURITY_ADMIN_PASSWORD"],
        })
        assert login.ok, (login.status, login.text())
        page.goto(f"{grafana_url}/d/ospf-monitor")
        try:
            expect(page.get_by_role("heading", name="Topología de red")).to_be_visible(timeout=30_000)
        except AssertionError:
            print("Errores del navegador:", errors, file=sys.stderr)
            print(page.locator("body").inner_text()[:2200], file=sys.stderr)
            raise
        status(page, "API disponible")
        graph = page.locator(".ospf-graph")
        primary = link(page, "10", "Operativo")
        backup = graph.get_by_role("button", name="PERIFERICO a UADY-CENTRO · 1 Gbps · 192.158.60.0/30 · Operativo", exact=True)
        expect(primary).to_be_visible()
        expect(backup).to_be_visible()
        assert primary.locator("path").first.get_attribute("d") != backup.locator("path").first.get_attribute("d")
        primary.focus()
        primary.press("Enter")
        expect(page.locator(".ospf-details")).to_contain_text("10.10.12.0/30")
        routes = page.locator(".ospf-section").filter(has=page.get_by_role("heading", name="Rutas OSPF"))
        routes.get_by_label("Dispositivo").select_option("uady")
        expect(routes.locator("tbody tr")).to_have_count(2)
        expect(routes.locator("tbody")).not_to_contain_text("PERIFERICO")
        expect(page).to_have_url(re.compile("var-dispositivo=uady"))
        routes.get_by_label("Dispositivo").select_option("")
        expect(routes.locator("tbody tr")).to_have_count(4)
        scenario("failure")
        down = link(page, "10", "Caído")
        expect(down).to_be_visible(timeout=20_000)
        expect(down.locator("path").nth(1)).to_have_attribute("stroke", "#ff798a")
        expect(routes.locator("tbody tr").filter(has_text="sim-backup").get_by_text("ACTIVE", exact=True)).to_have_count(2)
        events = page.locator(".ospf-section").filter(has=page.get_by_role("heading", name="Historial de eventos"))
        events.get_by_label("Severidad").select_option("CRITICAL")
        expect(events.locator("tbody tr")).to_have_count(1)
        expect(events.locator("tbody")).to_contain_text("Caída de enlace")
        events.get_by_label("Severidad").select_option("")
        scenario("recovery")
        recovered = link(page, "10", "Cambio reciente")
        expect(recovered).to_be_visible(timeout=20_000)
        expect(recovered.locator("path").nth(1)).to_have_attribute("stroke", "#ffd479")
        expect(routes.locator("tbody tr").filter(has_text="sim-main").get_by_text("ACTIVE", exact=True)).to_have_count(2)
        scenario("discovery")
        expect(graph.get_by_role("button", name="ROUTER-SIM-01 · Router")).to_be_visible(timeout=20_000)
        scenario("outage")
        status(page, "API no disponible")
        expect(page.locator(".ospf-stats")).to_contain_text("Indeterminado")
        scenario("restore")
        status(page, "API disponible")
        scenario("stale")
        status(page, "Información desactualizada")
        scenario("restore")
        scenario("empty")
        expect(page.get_by_text("Sin datos de red en la última recolección.")).to_be_visible(timeout=20_000)
        page.set_viewport_size({"width": 412, "height": 860})
        expect(page.get_by_role("heading", name="OSPF Network Monitor", exact=True)).to_be_visible()
        if os.environ.get("OSPF_TEST_SCREENSHOT"):
            scenario("normal")
            expect(link(page, "10", "Operativo")).to_be_visible(timeout=20_000)
            page.set_viewport_size({"width": 1440, "height": 1000})
            page.evaluate("window.scrollTo(0,0)")
            page.screenshot(path=os.environ["OSPF_TEST_SCREENSHOT"])
        browser.close()
finally:
    scenario("normal")
print("Dashboard en navegador: refresco, enlaces paralelos, colores, selección, filtros y escenarios correctos.")
