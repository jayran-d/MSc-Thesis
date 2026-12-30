import json

from requests import Response


def print_api_response(
    method: str, endpoint: str, response: Response, secret: str | None = None
) -> None:
    try:
        body = json.dumps(response.json(), indent=4)
    except ValueError:
        body = response.text or "(Empty response)"

    if secret:
        endpoint = endpoint.replace(secret, "[REDACTED]")
        body = body.replace(secret, "[REDACTED]")

    print("\n" + "=" * 60)
    print("API RESPONSE")
    print("=" * 60)
    print(f"Method:       {method}")
    print(f"Endpoint:     {endpoint}")
    print(f"Status:       {response.status_code} {response.reason}")
    print(f"Elapsed time: {response.elapsed.total_seconds():.3f}s")
    print("\nResponse body:")
    print(body)
    print("=" * 60)
