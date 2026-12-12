import requests

from pydantic import TypeAdapter

from .models import *

from debugging.api_debug import print_api_response

BASE_URL = "https://api.sporestack.com"

GET_REQ = "GET"
POST_REQ = "POST"
DEL_REQ = "DELETE"

class SporeStackError(RuntimeError):
    """Raised when a SporeStack API request fails."""

class SporeStackClient:

    def __init__(self, token: str | None = None, debug: bool = False) -> None:
        self.base_url = BASE_URL
        self.token = token
        self.debug = debug
        self.session = requests.Session()
        self.servers = {}
        
    # ========================================================
    # Internal HTTP helpers
    # ========================================================

    def _request(self, method: str, endpoint: str, **kwargs):

        url = f"{self.base_url}{endpoint}"

        try:
            response = self.session.request(method=method, url=url, timeout=30, **kwargs)
        except requests.RequestException as e:
            raise SporeStackError(f"{method} request failed: {e}") from None

        if self.debug:
            print_api_response(method, endpoint, response)

        if not 200 <= response.status_code < 300:
            raise SporeStackError(f"{method} request failed ({response.status_code}): {response.text}")

        if response.status_code == 204 or not response.content:
            return None

        try:
            return response.json()
        except ValueError:
            raise SporeStackError("SporeStack returned an invalid JSON response.") from None

    def _get_token(self) -> str:
        if not self.token:
            raise SporeStackError("No SporeStack token configured.")
        return self.token

    def set_token(self, token: str) -> None:
        self.token = token

    def close(self) -> None:
        self.session.close()

    # ========================================================
    # Resource discovery
    # ========================================================

    def get_flavors(self, provider: Provider | None = None) -> list[Flavor]:
        params = {"provider": provider.value} if provider is not None else {}

        data = self._request(GET_REQ, "/slugs/flavors", params=params)

        return TypeAdapter(list[Flavor]).validate_python(data)

    def get_operating_systems(self, provider: Provider | None = None) -> list[OperatingSystem]:
        params = {"provider": provider.value} if provider is not None else {}

        data = self._request(GET_REQ, "/slugs/os", params=params)

        return TypeAdapter(list[OperatingSystem]).validate_python(data)

    def get_available_regions(self, provider: Provider, flavor: str) -> list[str]:
        data = self._request(GET_REQ, f"/availability/by-flavor/{provider.value}/{flavor}")

        return TypeAdapter(list[str]).validate_python(data)

    # ========================================================
    # Token and payment management
    # ========================================================

    def create_token(self, dollars: int, code: str | None = None) -> TokenInvoice:
        request = TokenCreateRequest(dollars=dollars, code=code)

        data = self._request(POST_REQ, "/token", json=request.model_dump(mode="json", exclude_none=True))

        return TokenInvoice.model_validate(data)

    def top_up_token(self, dollars: int) -> Invoice:
        request = TokenTopUpRequest(dollars=dollars)
        data = self._request(POST_REQ, f"/token/{self._get_token()}/add", json=request.model_dump(mode="json"))
        return Invoice.model_validate(data)

    def get_invoice(self, invoice_id: str) -> Invoice:

        data = self._request(GET_REQ, f"/token/{self._get_token()}/invoices/{invoice_id}")

        return Invoice.model_validate(data)

    def get_balance(self) -> TokenBalance:

        data = self._request(GET_REQ, f"/token/{self._get_token()}/balance")

        return TokenBalance.model_validate(data)

    # ========================================================
    # Server management
    # ========================================================

    def launch_server(self, request: ServerLaunchRequest) -> ServerLaunchResponse:

        data = self._request(POST_REQ, f"/token/{self._get_token()}/servers", json=request.model_dump(mode="json"))

        return ServerLaunchResponse.model_validate(data)

    def get_server(self, machine_id: str) -> Server:

        data = self._request(GET_REQ, f"/token/{self._get_token()}/servers/{machine_id}")

        return Server.model_validate(data)

    def get_servers(self) -> list[Server]:

        data = self._request(GET_REQ, f"/token/{self._get_token()}/servers")

        return ServerList.model_validate(data).servers

    def delete_server(self, machine_id: str) -> None:

        self._request(DEL_REQ, f"/token/{self._get_token()}/servers/{machine_id}")
        # TODO: add error handling here
