import json
import re
import sys
from datetime import datetime
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


env = json.load(sys.stdin)["services"]["grafana"]["environment"]
url = env["OSPF_API_URL"].rstrip("/")
header = env["OSPF_AUTH_HEADER"]
value = env["OSPF_AUTH_VALUE"]
origin = urlparse(url)
if origin.scheme not in ("http", "https") or not origin.hostname or origin.username or origin.query or origin.fragment:
    sys.exit("MONITOR_URL debe ser una URL HTTP(S) sin credenciales, consulta o fragmento.")
if not re.fullmatch(r"[A-Za-z0-9!#$%&'*+.^_`|~-]+", header) or not value.strip() or "\r" in value or "\n" in value:
    sys.exit("Configura un encabezado y un valor de autenticación válidos.")
if env["GF_SECURITY_ADMIN_PASSWORD"] == "cambiar-esta-contrasena":
    sys.exit("Cambia la contraseña de ejemplo de Grafana para producción.")

client = build_opener(NoRedirect())
for endpoint, collections in (("topology", ("nodes", "links")), ("routes", ("routes",)), ("events", ("events",))):
    try:
        with client.open(Request(f"{url}/api/v1/{endpoint}", headers={header: value}), timeout=8) as response:
            payload = json.load(response)
        stamp = datetime.fromisoformat(payload["collected_at"].replace("Z", "+00:00"))
        if stamp.utcoffset() is None or not all(isinstance(payload[key], list) for key in collections):
            raise ValueError("contrato inválido")
    except HTTPError as error:
        sys.exit(f"Monitor /{endpoint}: HTTP {error.code}. Comprueba URL y autenticación.")
    except (URLError, TimeoutError):
        sys.exit(f"Monitor /{endpoint}: sin conexión. Comprueba ruta, puerto y TLS.")
    except (KeyError, TypeError, AttributeError, ValueError):
        sys.exit(f"Monitor /{endpoint}: respuesta incompatible. Comprueba docs/api-contract.md.")
    print(f"Monitor /{endpoint}: contrato básico correcto")
