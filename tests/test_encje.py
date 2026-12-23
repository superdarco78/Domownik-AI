from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.domownik.const import DOMAIN


async def test_encje_i_opcje(hass):
    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "conversation", {})
    entry = MockConfigEntry(domain=DOMAIN, title="Duch", data={"agent": "conversation.home_assistant", "name": "Duch"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    ids = {s.entity_id for s in hass.states.async_all() if s.entity_id.split(".")[0] in
           ("switch", "select", "number", "button", "todo", "sensor")}
    nazwy = {hass.states.get(i).name for i in ids}
    for n in ("🤫 Daj mi spokój", "💬 Sam zagaduje", "🎭 Charakter", "🗣️ Gadatliwość", "🔑 Gdzie co leży",
              "🧠 Co Duch pamięta", "😊 Nastrój Ducha", "🎄 Najbliższa okazja", "🌙 Zrób przegląd teraz"):
        assert any(n in x for x in nazwy), (n, nazwy)
    spokoj = next(i for i in ids if "Daj mi spokój" in hass.states.get(i).name)
    await hass.services.async_call("switch", "turn_on", {"entity_id": spokoj}, blocking=True)
    assert hass.states.get(spokoj).state == "on"
    gad = next(i for i in ids if i.startswith("number.") and "Gadatliwość" in hass.states.get(i).name)
    await hass.services.async_call("number", "set_value", {"entity_id": gad, "value": 5}, blocking=True)
    eng = hass.data[DOMAIN][entry.entry_id]
    assert eng.options["gadatliwosc"] == 5
    ch = next(i for i in ids if i.startswith("select.") and "Charakter" in hass.states.get(i).name)
    await hass.services.async_call("select", "select_option", {"entity_id": ch, "option": "Luzak"}, blocking=True)
    assert eng.options["persona"] == "luzak"
    rz = next(i for i in ids if "Gdzie co leży" in hass.states.get(i).name)
    await hass.services.async_call("todo", "add_item", {"entity_id": rz, "item": "pilot: na kanapie"}, blocking=True)
    from custom_components.domownik.rzeczy import szybko
    assert "kanapie" in szybko(hass, "gdzie jest pilot")
    # Konfiguruj: menu działów
    r = await hass.config_entries.options.async_init(entry.entry_id)
    assert r["type"] == "menu" and "noc" in r["menu_options"]
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "noc"})
    assert r["type"] == "form"
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"noc_tylko_panel": False, "noc_z_sytuacji": True,
                                                                          "quiet_start": "22:30:00", "quiet_end": "07:00:00"})
    assert r["type"] == "create_entry" and entry.options["noc_tylko_panel"] is False
    await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(entry.entry_id)
