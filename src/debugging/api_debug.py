import json


def print_api_response(method: str, endpoint: str, response, secret: str | None = None) -> None:

    print("\n" + "=" * 60)
    print("API RESPONSE")
    print("=" * 60)

    if secret:
        endpoint = endpoint.replace(secret, "[REDACTED]")

    print(f"Method:       {method}")
    print(f"Endpoint:     {endpoint}")
    print(f"Status:       {response.status_code} {response.reason}")
    print(f"Elapsed time: {response.elapsed.total_seconds():.3f}s")

    print("\nResponse body:")

    try:
        body = json.dumps(response.json(), indent=4)
    except ValueError:
        body = response.text or "(Empty response)"

    if secret:
        body = body.replace(secret, "[REDACTED]")

    print(body)
    print("=" * 60)