"""Whatever is sent, the answer says what was wrong with it: never a failure with no words."""

import httpx
import pytest

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


@pytest.mark.parametrize(
    "body",
    [
        '{"full_name": "\\ud800"}',  # half of an emoji, as a program that cut one in two sends
        '{"full_name": "Siti", "birth_place": {"lat": NaN}}',
        '{"full_name": "Siti", "birth_place": {"lat": 1e999}}',
        '{"full_name": "Siti", "birth_date": "\\ud800"}',
        "NaN",
    ],
)
async def test_what_cant_be_written_back_is_refused_in_words(
    client: httpx.AsyncClient, body: str
) -> None:
    answer = await client.post(
        "/api/persons", content=body, headers={"content-type": "application/json"}
    )

    assert answer.status_code == 422
    [wrong] = answer.json()["detail"]
    assert wrong["loc"][0] == "body"
    assert wrong["msg"]
