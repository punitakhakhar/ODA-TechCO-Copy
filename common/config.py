"""Service registry. Each microservice runs as its own process with its own SQLite DB.
Override any URL with env var ODA_<NAME>_URL (e.g. for docker-compose)."""
import os

PORTS = {
    "gateway": 8100,
    "catalog": 8101,      # TMFC001 Product Catalog Mgmt        - TMF620
    "party": 8102,        # TMFC028 Party / TMFC024 Billing Acct - TMF632, TMF666
    "ordering": 8103,     # TMFC002/003 Order Capture + Orch.    - TMF622
    "fulfillment": 8104,  # TMFC007/011/005/008/012/055/009      - TMF641/652/637/638/639/653/645
    "usage": 8105,        # TMFC040 Product Usage Mgmt           - TMF635
    "billing": 8106,      # TMFC031/030/035 Bill Calc/Gen/Inquiry- TMF678
    "payment": 8107,      # TMFC029 Payment + Debt Collection    - TMF676
    "trouble": 8108,      # T2R/P2S: TMF621/656/642/655          - Fault Mgmt TMFC043
    "interaction": 8109,  # TMFC023 Party Interaction + event hub- TMF683/TMF681
}

def url(name: str) -> str:
    return os.environ.get(f"ODA_{name.upper()}_URL", f"http://127.0.0.1:{PORTS[name]}")

DATA_DIR = os.environ.get("ODA_DATA_DIR", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data"))
GST_RATE = 0.18
CURRENCY = "INR"
