"""验收 1：响应里不出现联系字段。

不只是「响应里没有 phone 这个键」——还要求上游确实塞了联系字段（证明测试不是空转），
并且这些字段的**值**（手机号、微信号、邮箱）也不能出现在响应文本里。
"""

from __future__ import annotations

import json

from app.serializers import (
    COMPANY_FIELDS,
    CONTACT_FIELD_NAMES,
    GUEST_FIELDS,
    scan_contact_leaks,
    serialize_company,
    serialize_guest,
)
from tests.conftest import PUBLISHED_SLUG, load_json

DETAIL = "/api/mini/podcast/episodes"


def test_upstream_stub_really_carries_contact_fields():
    """如果上游 fixture 里没有联系字段，下面几个断言就是空转 —— 先把它钉死。"""
    companies = load_json("stub_member_companies.json")["items"]
    assert companies
    for company in companies:
        assert {"phone", "mobile", "wechat", "email", "contact_person"} <= set(company)


def test_upstream_company_has_more_than_five_capability_tags():
    companies = load_json("stub_member_companies.json")["items"]
    assert len(companies[0]["capability_tags"]) == 7


async def test_response_has_no_contact_keys(client):
    payload = (await client.get(f"{DETAIL}/{PUBLISHED_SLUG}")).json()
    assert scan_contact_leaks(payload) == []

    keys = set()

    def collect(node):
        if isinstance(node, dict):
            for key, value in node.items():
                keys.add(key)
                collect(value)
        elif isinstance(node, list):
            for value in node:
                collect(value)

    collect(payload)
    assert not (keys & CONTACT_FIELD_NAMES)


async def test_response_text_has_no_contact_values(client):
    response = await client.get(f"{DETAIL}/{PUBLISHED_SLUG}")
    raw = response.text
    companies = load_json("stub_member_companies.json")["items"]

    for company in companies:
        assert company["phone"] not in raw
        assert company["mobile"] not in raw
        assert company["wechat"] not in raw
        assert company["email"] not in raw
        assert company["contact_person"] not in raw


async def test_response_uses_whitelist_keys(client):
    payload = (await client.get(f"{DETAIL}/{PUBLISHED_SLUG}")).json()
    for guest in payload["guests"]:
        assert set(guest) == set(GUEST_FIELDS) | {"company"}
        assert set(guest["company"]) == set(COMPANY_FIELDS)


async def test_capability_tags_are_capped(client):
    payload = (await client.get(f"{DETAIL}/{PUBLISHED_SLUG}")).json()
    for guest in payload["guests"]:
        assert len(guest["company"]["capability_tags"]) <= 5


def test_capability_tags_six_inputs_five_outputs():
    """明显写死一条：6 个标签进，5 个出。"""
    company = serialize_company(
        {
            "id": "co-77",
            "short_name": "示例企业",
            "logo_url": "https://cdn.example-podcast.test/logo/co-77.png",
            "capability_tags": ["一", "二", "三", "四", "五", "六"],
            "certification_level": "C",
        }
    )
    assert company["capability_tags"] == ["一", "二", "三", "四", "五"]


def test_serialize_company_drops_unknown_and_contact_fields():
    raw = {
        "id": "co-9",
        "short_name": "示例企业",
        "logo_url": "https://cdn.example-podcast.test/logo/co-9.png",
        "capability_tags": ["a", "b", "c", "d", "e", "f"],
        "certification_level": "B",
        "phone": "13800000000",
        "wechat_id": "wx_9",
        "owner_mobile": "13800000009",
    }
    company = serialize_company(raw)
    assert set(company) == set(COMPANY_FIELDS)
    assert company["capability_tags"] == ["a", "b", "c", "d", "e"]
    assert "phone" not in company
    assert "wechat_id" not in company


def test_serialize_guest_without_company():
    guest = {"display_name": "匿名", "job_title": None, "role": "嘉宾", "company_id": "co-none"}
    payload = serialize_guest(guest, {})
    assert payload == {
        "display_name": "匿名",
        "job_title": None,
        "role": "嘉宾",
        "company": None,
    }


def test_scan_contact_leaks_catches_nested_pollution():
    polluted = {"guests": [{"company": {"phone": "138", "nested": {"wechat": "x"}}}]}
    hits = scan_contact_leaks(polluted)
    assert "guests[0].company.phone" in hits
    assert "guests[0].company.nested.wechat" in hits


def test_contact_field_names_cover_history():
    for legacy in ("owner_mobile", "wechat_id", "contact_email"):
        assert legacy in CONTACT_FIELD_NAMES
