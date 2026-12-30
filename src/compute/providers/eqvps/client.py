from decimal import Decimal

import requests

from compute.providers.eqvps.models import (
    AuthResponse,
    Balance,
    CancellationRequest,
    CancellationResponse,
    Checkout,
    CheckoutResponse,
    LoginRequest,
    OrderLimits,
    OrderRequest,
    OrderResponse,
    OrdersResponse,
    PaymentIntent,
    PaymentIntentResponse,
    Product,
    ProductsResponse,
    RegisterRequest,
    Service,
    ServiceResponse,
    ServicesResponse,
    TopUpRequest,
    TopUpResponse,
)

BASE_URL = "https://api.eqvps.com/api/v1/eqvps"


class EQVPSError(Exception):
    pass


class EQVPSClient:
    def __init__(self, token: str | None = None, debug: bool = False):
        self.token = token
        self.debug = debug
        self.session = requests.Session()

    def set_token(self, token: str):
        if not token.strip():
            raise ValueError("Token cannot be empty.")

        self.token = token.strip()

    def close(self):
        self.session.close()

    def _request(self, method: str, endpoint: str, auth: bool = True, **kwargs):
        headers = {}

        if auth:
            if not self.token:
                raise EQVPSError("No API token configured.")

            headers["Authorization"] = f"Bearer {self.token}"

        try:
            response = self.session.request(
                method,
                f"{BASE_URL}{endpoint}",
                headers=headers,
                timeout=30,
                allow_redirects=False,
                **kwargs,
            )
        except requests.RequestException:
            raise EQVPSError(f"Request failed: {method} {endpoint}") from None

        if self.debug:
            print(f"{method} {endpoint}")
            print(f"Status: {response.status_code}")
            print(f"Elapsed: {response.elapsed.total_seconds():.3f}s")

        if not response.ok:
            raise EQVPSError(
                f"{method} {endpoint}: HTTP {response.status_code} {response.reason}\n{response.text}"
            )

        if not 200 <= response.status_code < 300:
            raise EQVPSError(
                f"{method} {endpoint}: HTTP {response.status_code} {response.reason}"
            )

        try:
            return response.json()
        except ValueError:
            raise EQVPSError("Invalid JSON response.") from None

    def register(self, email: str, token_ttl_days: int = 365) -> AuthResponse:
        request = RegisterRequest(email=email, token_ttl_days=token_ttl_days)
        data = self._request(
            "POST", "/auth/register", auth=False, json=request.model_dump()
        )

        return AuthResponse.model_validate(data)

    def login(
        self, email: str, password: str, token_ttl_days: int = 365
    ) -> AuthResponse:
        request = LoginRequest(
            email=email, password=password, token_ttl_days=token_ttl_days
        )
        data = self._request(
            "POST", "/auth/login", auth=False, json=request.model_dump()
        )

        return AuthResponse.model_validate(data)

    def send_email_verification(self) -> dict:
        return self._request("POST", "/auth/email/verification/send")

    def confirm_email_verification(self, code: str) -> dict:
        if len(code) != 6:
            raise ValueError("Expected a six-digit verification code.")

        return self._request(
            "POST", "/auth/email/verification/confirm", json={"code": code}
        )

    def get_balance(self) -> Balance:
        data = self._request("GET", "/balance")
        return Balance.model_validate(data)

    def get_products(self) -> list[Product]:
        data = self._request("GET", "/products", auth=False)
        return ProductsResponse.model_validate(data).data

    def get_order_limits(
        self, product: str, months: int = 1, location: str | None = None
    ) -> OrderLimits:
        params = {"product": product, "months": months}

        if location:
            params["location"] = location

        data = self._request("GET", "/orders/limits", auth=False, params=params)

        return OrderLimits.model_validate(data)

    def top_up_balance(self, amount: Decimal) -> TopUpResponse:
        request = TopUpRequest(amount=amount)

        data = self._request(
            "POST", "/balance/topup", json={"amount": float(request.amount)}
        )

        return TopUpResponse.model_validate(data)

    # Payment intents (undocumented checkout API). Found this by monitoring calls the normal website checkout makes.

    def create_payment_intent(self, checkout_token: str) -> PaymentIntent:
        data = self._request(
            "POST",
            f"/pay/t/{checkout_token}/intents",
            auth=False,
            json={"network": "btc-btc", "via": "crypto"},
        )

        return PaymentIntentResponse.model_validate(data).data

    def get_payment_intent(self, checkout_token: str, intent_id: str) -> PaymentIntent:
        data = self._request(
            "GET", f"/pay/t/{checkout_token}/intents/{intent_id}", auth=False
        )

        return PaymentIntentResponse.model_validate(data).data

    def get_checkout(self, checkout_token: str) -> Checkout:
        data = self._request("GET", f"/pay/t/{checkout_token}", auth=False)

        return CheckoutResponse.model_validate(data).data

    # ---------

    def create_order(self, request: OrderRequest) -> OrderResponse:
        data = self._request(
            "POST", "/orders", json=request.model_dump(mode="json", exclude_none=True)
        )

        return OrderResponse.model_validate(data)

    def get_orders(self) -> OrdersResponse:
        data = self._request("GET", "/orders/list")

        return OrdersResponse.model_validate(data)

    def get_services(self) -> list[Service]:
        data = self._request("GET", "/services")

        return ServicesResponse.model_validate(data).data

    def get_service(self, service_id: str) -> Service:
        data = self._request("GET", f"/services/{service_id}")

        return ServiceResponse.model_validate(data).data

    def cancel_service(
        self, service_id: str, request: CancellationRequest
    ) -> CancellationResponse:
        data = self._request(
            "POST",
            f"/services/{service_id}/cancel",
            json=request.model_dump(mode="json", exclude_none=True),
        )

        return CancellationResponse.model_validate(data)
