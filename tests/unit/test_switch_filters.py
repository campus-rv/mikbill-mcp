"""The ip and name filters of mb_list_switches.

An installation has hundreds of switches, more than a client may keep of one tool result, so a switch must be findable
without reading the whole list. switchlistflex takes no parameters: the filters are applied to the returned rows.
"""

import pytest

from conftest import FakeClient
from mb_mcp.endpoints import ALL
from mb_mcp.runtime import Runtime

READ = frozenset({"read"})
SWITCHES = "/json/users/switchlistflex"

ROWS = [
    {"swid": "1", "nameswitch": "Core-Main", "ip": "192.0.2.1"},
    {"swid": "2", "nameswitch": "access-main-1", "ip": "192.0.2.10"},
    {"swid": "3", "nameswitch": "Вокзальна 5", "ip": "192.0.2.100"},
    {"swid": "4", "nameswitch": "no address", "ip": ""},
]


def make_runtime(settings, data=ROWS):
    fake = FakeClient({SWITCHES: {"success": True, "data": data}})
    return Runtime(settings, fake), fake


async def swids(rt, args):
    r = await rt.execute("mb_list_switches", args, READ)
    assert r["ok"], r
    return [x["swid"] for x in r["data"]]


def test_the_filters_are_described_optional_strings_on_a_read_only_tool(settings):
    ep = next(e for e in ALL if e.tool == "mb_list_switches")
    d = Runtime(settings, FakeClient()).describe(ep)
    schema = d["inputSchema"]
    for name in ("ip", "name"):
        assert schema["properties"][name]["type"] == "string" and schema["properties"][name]["description"]
    assert "swid" in schema["properties"]["ip"]["description"]
    assert "ip" in d["description"] and schema["required"] == [] and ep.is_read


async def test_without_a_filter_every_switch_is_returned(settings):
    rt, fake = make_runtime(settings)
    r = await rt.execute("mb_list_switches", {}, READ)
    assert r["data"] == ROWS and r["totalCount"] == 4 and r["truncated"] is False
    assert fake.posted(SWITCHES) == [{}]


async def test_ip_is_the_whole_address_and_is_not_sent_to_mikbill(settings):
    rt, fake = make_runtime(settings)
    r = await rt.execute("mb_list_switches", {"ip": " 192.0.2.1 "}, READ)
    assert r["data"] == [ROWS[0]] and r["totalCount"] == 1 and r["truncated"] is False  # not .10 or .100
    assert fake.posted(SWITCHES) == [{}]
    assert await swids(rt, {"ip": "192.0.2"}) == []


@pytest.mark.parametrize("name,found", [("MAIN", ["1", "2"]), ("access-main-1", ["2"]), ("вокзальна", ["3"]),
                                        ("nothing", [])])
async def test_name_is_a_part_of_the_name_ignoring_case(settings, name, found):
    rt, fake = make_runtime(settings)
    assert await swids(rt, {"name": name}) == found
    assert fake.posted(SWITCHES) == [{}]


async def test_both_filters_must_match(settings):
    rt, _ = make_runtime(settings)
    assert await swids(rt, {"name": "main", "ip": "192.0.2.10"}) == ["2"]
    assert await swids(rt, {"name": "core", "ip": "192.0.2.10"}) == []


@pytest.mark.parametrize("args", [{"ip": ""}, {"name": "  "}, {"ip": "", "name": ""}])
async def test_an_empty_filter_is_not_set(settings, args):
    rt, _ = make_runtime(settings)
    assert await swids(rt, args) == ["1", "2", "3", "4"]


async def test_a_switch_past_the_first_page_is_found_and_matches_are_paged(settings):
    many = [{"swid": str(i), "nameswitch": f"sw{i}", "ip": f"198.51.{i // 250}.{i % 250}"} for i in range(1, 601)]
    rt, _ = make_runtime(settings, many)
    assert await swids(rt, {"ip": "198.51.2.100"}) == ["600"]
    r = await rt.execute("mb_list_switches", {"name": "sw1", "limit": 5, "offset": 5}, READ)
    assert r["totalCount"] == 111 and r["truncated"] is True and r["next_offset"] == 10
    assert [x["swid"] for x in r["data"]] == ["14", "15", "16", "17", "18"]


@pytest.mark.parametrize("args", [{"ip": 10}, {"ip": None}, {"name": ["a"]}, {"name": True}, {"ip": "1" * 5000},
                                  {"swid": 1}])
async def test_bad_filters_are_refused_before_anything_is_sent(settings, args):
    rt, fake = make_runtime(settings)
    r = await rt.execute("mb_list_switches", args, READ)
    assert r["error"]["code"] == "validation"
    assert fake.calls == []
