System.register(["react", "@grafana/data", "@grafana/runtime"], function (exports) {
  "use strict";
  let React, PanelPlugin, locationService, h;

  const eventTypes = {
    LINK_DOWN: "Caída de enlace", LINK_UP: "Recuperación de enlace",
    ROUTE_CHANGE: "Cambio de ruta", ADJACENCY_DOWN: "Pérdida de adyacencia",
    ADJACENCY_UP: "Recuperación de adyacencia", DEVICE_DISCOVERED: "Dispositivo descubierto",
  };
  const color = { UP: "#58dab0", DOWN: "#ff798a", RECENT: "#ffd479", UNKNOWN: "#a2afc1" };
  const dateFormat = new Intl.DateTimeFormat("es-MX", { dateStyle: "short", timeStyle: "medium", hourCycle: "h23" });
  const date = (value) => Number.isFinite(Date.parse(value)) ? dateFormat.format(new Date(value)) : "—";
  const bandwidth = (value) => value == null ? "—" : value >= 1000 ? (value / 1000) + " Gbps" : value + " Mbps";
  const linkStatus = (link) => link.status === "DOWN" ? "DOWN" :
    link.status === "UP" ? (link.recent_change ? "RECENT" : "UP") : "UNKNOWN";
  const statusText = { UP: "Operativo", DOWN: "Caído", RECENT: "Cambio reciente", UNKNOWN: "Desconocido" };
  const interfacePair = (link) => [link.source_interface ?? "—", link.target_interface ?? "—"].join(" / ");

  function snapshot(data, refId, collections) {
    const frame = data.series.find((series) => series.refId === refId);
    const value = frame?.fields.find((field) => field.name === "payload")?.values[0];
    if (data.errors?.some((error) => error.refId === refId) || !value) return null;
    try {
      const result = JSON.parse(value);
      if (!Number.isFinite(Date.parse(result.collected_at)) ||
          !collections.every((key) => Array.isArray(result[key]))) return null;
      return result;
    } catch {
      return null;
    }
  }

  function layout(nodes, links) {
    const width = Math.max(820, nodes.length * 115);
    const height = Math.round(width * 0.53);
    const positions = new Map(nodes.map((node, index) => {
      const angle = -Math.PI / 2 + index * 2 * Math.PI / nodes.length;
      return [node.id, { x: width / 2 + Math.cos(angle) * (width / 2 - 105),
        y: height / 2 + Math.sin(angle) * (height / 2 - 66) }];
    }));
    const groups = new Map();
    for (const link of links) {
      if (!positions.has(link.source) || !positions.has(link.target)) continue;
      const key = JSON.stringify([link.source, link.target].sort());
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(link);
    }
    const edges = [...groups.values()].flatMap((group) => group.map((link, index) => {
      const [first, second] = [link.source, link.target].sort();
      const a = positions.get(first), b = positions.get(second);
      if (first === second) {
        const size = 48 + index * 24;
        return { link, path: "M " + a.x + " " + a.y + " c " + (-size) + " " + (-size) +
          " " + size + " " + (-size) + " 0 0", x: a.x, y: a.y - size * 0.75 };
      }
      const length = Math.hypot(b.x - a.x, b.y - a.y) || 1;
      const offset = (index - (group.length - 1) / 2) * 76;
      const mid = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 };
      const control = { x: mid.x - (b.y - a.y) / length * offset, y: mid.y + (b.x - a.x) / length * offset };
      return { link, path: "M " + a.x + " " + a.y + " Q " + control.x + " " + control.y + " " + b.x + " " + b.y,
        x: (mid.x + control.x) / 2, y: (mid.y + control.y) / 2 };
    }));
    return { width, height, positions, edges };
  }

  function section(title, ...children) {
    return h("section", { className: "ospf-section" }, h("h2", null, title), ...children);
  }

  function badge(text, tint) {
    return h("span", { className: "ospf-badge", style: { color: tint } }, text);
  }

  function table(headings, rows, empty) {
    if (!rows.length) return h("p", { className: "ospf-muted" }, empty);
    return h("div", { className: "ospf-table", tabIndex: 0 }, h("table", null,
      h("thead", null, h("tr", null, headings.map((label) => h("th", { key: label, scope: "col" }, label)))),
      h("tbody", null, rows.map(({ key, cells }) => h("tr", { key },
        cells.map((value, index) => h("td", { key: index }, value ?? "—")))))));
  }

  function select(label, value, onChange, choices) {
    return h("label", null, label, h("select", { "aria-label": label, value, onChange: (event) => onChange(event.target.value) },
      choices.map(([id, name]) => h("option", { key: id, value: id }, name))));
  }

  function Graph({ nodes, links, names }) {
    const [selected, setSelected] = React.useState(null);
    const [expanded, setExpanded] = React.useState(false);
    const { width, height, positions, edges } = layout(nodes, links);
    const item = selected && (selected.kind === "node" ? nodes : links).find((entry) => entry.id === selected.id);
    const activate = (kind, id, label) => {
      const action = () => setSelected({ kind, id });
      return { tabIndex: 0, role: "button", "aria-label": label, onClick: action,
        onKeyDown: (event) => {
          if (event.key === "Enter" || event.key === " ") {
            event.preventDefault();
            action();
          }
        } };
    };
    return h(React.Fragment, null,
      h("div", { className: "ospf-legend" }, Object.keys(color).map((id) => h("span", { key: id },
        badge(statusText[id], color[id])))),
      h("button", { type: "button", className: "ospf-graph-zoom", "aria-pressed": expanded,
        onClick: () => setExpanded(!expanded) }, expanded ? "Ajustar topología" : "Ampliar topología"),
      h("div", { className: expanded ? "ospf-graph ospf-graph-expanded" : "ospf-graph",
        tabIndex: expanded ? 0 : undefined, role: "region", "aria-label": "Vista de topología" },
      h("svg", { viewBox: "0 0 " + width + " " + height,
        style: expanded ? { minWidth: width } : undefined, "aria-label": "Topología interactiva" },
        edges.map(({ link, path, x, y }) => {
          const state = linkStatus(link);
          const label = bandwidth(link.bandwidth_mbps) + " · " + (link.subnet ?? "sin subred");
          const labelWidth = Math.max(110, label.length * 7 + 18);
          return h("g", { key: link.id, ...activate("link", link.id,
            names(link.source) + " a " + names(link.target) + " · " + label + " · " + statusText[state]) },
            h("path", { d: path, fill: "none", stroke: "transparent", strokeWidth: 18 }),
            h("path", { d: path, fill: "none", stroke: color[state], strokeWidth: 3,
              strokeDasharray: state === "DOWN" ? "8 5" : state === "UNKNOWN" ? "3 5" : undefined }),
            h("rect", { x: x - labelWidth / 2, y: y - 11, width: labelWidth, height: 22, rx: 6, fill: "#101b29", stroke: color[state] }),
            h("text", { x, y: y + 4, textAnchor: "middle", fill: color[state] }, label));
        }),
        nodes.map((node) => {
          const { x, y } = positions.get(node.id);
          const box = Math.max(144, Math.min(200, node.name.length * 8 + 28));
          return h("g", { key: node.id, ...activate("node", node.id, node.name + " · " + node.type) },
            h("title", null, node.name),
            h("rect", { x: x - box / 2, y: y - 22, width: box, height: 44, rx: 9, fill: "#1a2b40", stroke: "#6e9cc2" }),
            h("text", { x, y: y - 1, textAnchor: "middle", fill: "#eff6ff", fontWeight: 650 }, node.name),
            h("text", { x, y: y + 14, textAnchor: "middle", fill: "#b3c6dc", fontSize: 10 }, node.type));
        }))),
      h("p", { className: "ospf-details", "aria-live": "polite" }, item ?
        (selected.kind === "node" ? item.name + " · " + item.type + " · ID " + item.id :
          names(item.source) + " → " + names(item.target) + " · " + interfacePair(item) + " · " +
          bandwidth(item.bandwidth_mbps) + " · " + (item.subnet ?? "—") + " · " +
          statusText[linkStatus(item)] + " · Último cambio " + date(item.last_change)) :
        "Selecciona un nodo o enlace para consultar sus detalles."));
  }

  function Dashboard({ data, height }) {
    const topology = snapshot(data, "A", ["nodes", "links"]);
    const routing = snapshot(data, "B", ["routes"]);
    const history = snapshot(data, "C", ["events"]);
    const snapshots = [topology, routing, history].filter(Boolean);
    const disconnected = data.state === "Error" && !data.errors?.some((error) => error.refId);
    const failed = disconnected || Boolean(data.error || data.errors?.length);
    const loading = !snapshots.length && !failed && ["Loading", "NotStarted"].includes(data.state);
    const nodes = disconnected ? [] : topology?.nodes ?? [];
    const links = disconnected ? [] : topology?.links ?? [];
    const routes = disconnected ? [] : routing?.routes ?? [];
    const events = disconnected ? [] : history?.events ?? [];
    const collected = snapshots.map((item) => Date.parse(item.collected_at));
    const now = Date.now();
    const stale = collected.some((stamp) => now - stamp > 90_000);
    const ready = !failed && snapshots.length === 3;
    const integration = loading ? "Consultando API" : !snapshots.length || disconnected ? "API no disponible" :
      !ready ? "Integración parcial" : stale ? "Información desactualizada" : "API disponible";
    const empty = !nodes.length && !links.length && !routes.length && !events.length;
    const up = links.filter((link) => link.status === "UP").length;
    const down = links.filter((link) => link.status === "DOWN").length;
    const state = !ready || stale || !links.length ? "Indeterminado" : down ? "Degradado" :
      up === links.length ? "Operativo" : "Estado desconocido";
    const incidents = events.filter((event) =>
      ["CRITICAL", "WARNING"].includes(event.severity) && now - Date.parse(event.timestamp) <= 3_600_000);
    const byId = new Map(nodes.map((node) => [node.id, node.name]));
    const names = (id) => byId.get(id) ?? id;
    const readDevice = () => new URLSearchParams(window.location.search).get("var-dispositivo") ?? "";
    const [device, setDevice] = React.useState(readDevice);
    React.useEffect(() => {
      const sync = () => setDevice(readDevice());
      window.addEventListener("popstate", sync);
      return () => window.removeEventListener("popstate", sync);
    }, []);
    const changeDevice = (value) => {
      setDevice(value);
      locationService.partial({ "var-dispositivo": value || null }, true);
    };
    const [severity, setSeverity] = React.useState("");
    const [type, setType] = React.useState("");
    const [eventDevice, setEventDevice] = React.useState("");
    const [since, setSince] = React.useState("");
    const deviceOptions = (records) => [["", "Todos"], ...[...new Set(records)].sort().map((id) => [id, names(id)])];
    const stats = [
      ["Dispositivos", topology && !disconnected ? nodes.length : "—"],
      ["Enlaces", topology && !disconnected ? links.length : "—"],
      ["Activos", topology && !disconnected ? up : "—", color.UP],
      ["Caídos", topology && !disconnected ? down : "—", color.DOWN],
      ["Disponibilidad", links.length ? Math.round(100 * up / links.length) + "%" : "—"],
      ["Rutas OSPF activas", routing && !disconnected ? routes.filter((route) => route.status === "ACTIVE").length : "—"],
      ["Incidentes · 1 h", history && !disconnected ? incidents.length : "—"],
      ["Estado de red", state, state === "Degradado" ? color.DOWN : state === "Operativo" ? color.UP : color.UNKNOWN],
      ["Última actualización", !disconnected && collected.length ? date(new Date(Math.max(...collected)).toISOString()) : "—"],
    ];
    const eventLabel = (event) => eventTypes[event.type] ?? event.type;
    const shownEvents = events.filter((event) => (!severity || event.severity === severity) &&
      (!type || event.type === type) && (!eventDevice || event.device === eventDevice) &&
      (!since || Date.parse(event.timestamp) >= new Date(since + "T00:00:00").getTime()))
      .sort((a, b) => Date.parse(b.timestamp) - Date.parse(a.timestamp));
    return h("div", { className: "ospf-monitor", style: { height } },
      h("style", null, styles),
      h("header", { className: "ospf-header" },
        h("div", null, h("h1", null, "OSPF Network Monitor"),
          h("p", null, "Topología, enrutamiento e incidentes de red")),
        h("div", { className: "ospf-status", role: "status" },
          badge(integration, ready ? (stale ? color.RECENT : color.UP) : loading ? color.UNKNOWN : color.DOWN),
          snapshots.some((item) => item.simulated) && badge("Datos simulados", color.RECENT))),
      ready && empty && h("p", { className: "ospf-details" }, "Sin datos de red en la última recolección."),
      h("div", { className: "ospf-stats", "aria-label": "Indicadores generales" },
        stats.map(([label, value, tint]) => h("article", { key: label }, h("span", null, label),
          h("strong", { style: { color: tint } }, value)))),
      section("Topología de red", nodes.length ? h(Graph, { nodes, links, names }) :
        h("p", { className: "ospf-muted" }, topology && !disconnected ? "Sin dispositivos." : "Topología no disponible.")),
      section("Estado de enlaces", table(["Origen", "Destino", "Interfaces", "Ancho de banda", "Subred", "Estado", "Último cambio"],
        links.map((link) => ({ key: link.id, cells: [names(link.source), names(link.target), interfacePair(link),
          bandwidth(link.bandwidth_mbps), link.subnet, badge(statusText[linkStatus(link)], color[linkStatus(link)]),
          date(link.last_change)] })), topology && !disconnected ? "Sin enlaces." : "Enlaces no disponibles.")),
      section("Rutas OSPF", h("div", { className: "ospf-filters", key: "route-filters" },
        select("Dispositivo", device, changeDevice,
          deviceOptions([...nodes.map((node) => node.id), ...routes.map((route) => route.device), ...device ? [device] : []]))),
        table(["Dispositivo", "Red destino", "Siguiente salto", "Interfaz", "Costo", "Protocolo", "Estado"],
          routes.filter((route) => !device || route.device === device).map((route, index) => ({
            key: route.device + "-" + index, cells: [names(route.device), route.destination, route.next_hop,
              route.interface, route.cost, route.protocol, badge(route.status, route.status === "ACTIVE" ? color.UP : color.UNKNOWN)],
          })), routing && !disconnected ? "Sin rutas para la selección." : "Rutas no disponibles.")),
      section("Historial de eventos",
        h("div", { className: "ospf-filters", key: "event-filters" },
          select("Severidad", severity, setSeverity, [["", "Todas"], ["CRITICAL", "Crítica"], ["WARNING", "Advertencia"], ["INFO", "Informativa"]]),
          select("Tipo", type, setType, [["", "Todos"], ...[...new Set(events.map((event) => event.type))].sort()
            .map((id) => [id, eventTypes[id] ?? id])]),
          select("Dispositivo", eventDevice, setEventDevice, deviceOptions(events.map((event) => event.device))),
          h("label", null, "Desde", h("input", { type: "date", value: since, onChange: (event) => setSince(event.target.value) }))),
        table(["Fecha y hora", "Dispositivo", "Tipo", "Descripción", "Severidad", "Estado actual"],
          shownEvents.map((event) => ({ key: event.id, cells: [date(event.timestamp), names(event.device),
            badge(eventLabel(event), event.type.endsWith("_DOWN") ? color.DOWN : event.type.endsWith("_UP") ?
              color.UP : event.type === "ROUTE_CHANGE" ? color.RECENT : color.UNKNOWN), event.description,
            badge(event.severity, event.severity === "CRITICAL" ? color.DOWN :
              event.severity === "WARNING" ? color.RECENT : color.UP), event.current_status] })),
          !history || disconnected ? "Historial no disponible." : events.length ?
            "Sin eventos para estos filtros." : "Sin incidentes ni eventos registrados.")));
  }

  const styles = [
    ".ospf-monitor{overflow:auto;background:#0b1320;color:#edf4ff;font:14px system-ui,sans-serif;padding:clamp(10px,2vw,24px);border-radius:12px;container-type:inline-size}",
    ".ospf-monitor h1,.ospf-monitor h2,.ospf-monitor p{margin:0}",
    ".ospf-monitor h1{font-size:clamp(23px,3vw,34px);letter-spacing:-.035em;line-height:1.15}",
    ".ospf-monitor h2{font-size:17px;font-weight:650;margin-bottom:14px}",
    ".ospf-header{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:14px;padding:5px 0 20px}",
    ".ospf-header p,.ospf-muted,.ospf-stats article span{color:#abbdd3}",
    ".ospf-header p{margin-top:6px}",
    ".ospf-status,.ospf-legend,.ospf-filters{display:flex;gap:8px 12px;flex-wrap:wrap;align-items:center}",
    ".ospf-stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,115px),1fr));gap:8px;margin:0 0 14px}",
    ".ospf-stats article,.ospf-section{background:#111e2e;border:1px solid #293a50;border-radius:9px;padding:14px}",
    ".ospf-stats article span,.ospf-stats article strong{display:block}",
    ".ospf-stats article strong{font-size:clamp(15px,1.7vw,23px);margin-top:6px;line-height:1.15;overflow-wrap:anywhere}",
    ".ospf-section{margin-bottom:12px}",
    ".ospf-graph{overflow:auto;margin:10px 0;border-radius:8px;background:#0d1725;}",
    ".ospf-graph svg{width:100%;display:block;max-height:420px;font-size:12px}",
    ".ospf-graph [role=button]{cursor:pointer}",
    ".ospf-graph-zoom{display:none;color:#edf4ff;background:#162538;border:1px solid #40526a;border-radius:5px;padding:6px 10px;margin-top:8px;cursor:pointer}",
    ".ospf-graph-expanded svg{max-height:none}",
    "@container (max-width:600px){.ospf-graph-zoom{display:inline-block}.ospf-stats article{padding:9px}.ospf-section{padding:10px}}",
    "@container (max-width:360px){.ospf-stats{grid-template-columns:repeat(2,minmax(0,1fr))}.ospf-stats article:last-child{grid-column:1/-1}}",
    ".ospf-graph [role=button]:focus-visible{outline:2px solid #a8d3fc}",
    ".ospf-badge{display:inline-block;padding:3px 8px;border:1px solid currentColor;border-radius:5px;font-size:12px;font-weight:600}",
    ".ospf-details{background:#162538;border-radius:6px;padding:9px 12px;color:#c8d6e8}",
    ".ospf-table{overflow:auto;max-height:330px}",
    ".ospf-table table{width:100%;border-collapse:collapse;text-align:left;font-size:13px}",
    ".ospf-table th,.ospf-table td{padding:9px 10px;border-bottom:1px solid #2a3a50}",
    ".ospf-table th{position:sticky;top:0;background:#19293d;color:#c6d5e7;z-index:1;white-space:nowrap}",
    ".ospf-table tr:hover td{background:#19293d}",
    ".ospf-filters{margin-bottom:12px}",
    ".ospf-filters label{display:flex;gap:7px;align-items:center;color:#c6d5e7}",
    ".ospf-filters select,.ospf-filters input{background:#0b1624;color:#edf4ff;color-scheme:dark;border:1px solid #40526a;border-radius:5px;padding:5px 8px}",
  ].join("");

  return {
    setters: [
      function (module) { React = module.default || module; },
      function (module) { PanelPlugin = module.PanelPlugin; },
      function (module) { locationService = module.locationService; },
    ],
    execute: function () {
      h = React.createElement;
      exports("plugin", new PanelPlugin(Dashboard));
    },
  };
});
