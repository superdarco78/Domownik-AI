"""Listy Ducha w „Listach zadań” HA: gdzie co leży, przypomnienia, co pamięta (odhacz = zapomnij)."""

from __future__ import annotations

from homeassistant.components.todo import TodoItem, TodoItemStatus, TodoListEntity, TodoListEntityFeature
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.util import dt as dt_util

from .const import DOMAIN, SIGNAL_UPDATED
from .encje import DuchEncja, wspolne


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    eng = hass.data[DOMAIN][entry.entry_id]
    e = [Pamiec(eng)]
    if wspolne(hass, entry.entry_id):
        e += [Rzeczy(eng), Przypomnienia(eng)]
    async_add_entities(e)


def _st(hass):
    from .rece import _store  # noqa: PLC0415

    return _store(hass)


def _save(hass):
    from .rece import _save as z  # noqa: PLC0415

    z(hass)
    async_dispatcher_send(hass, SIGNAL_UPDATED)


class Rzeczy(DuchEncja, TodoListEntity):
    _attr_supported_features = (TodoListEntityFeature.CREATE_TODO_ITEM | TodoListEntityFeature.DELETE_TODO_ITEM
                                | TodoListEntityFeature.UPDATE_TODO_ITEM)

    def __init__(self, eng) -> None:
        super().__init__(eng, "lista_rzeczy", "🔑 Gdzie co leży", "mdi:key-chain")

    def _lista(self):
        return _st(self.hass).setdefault("rzeczy", [])

    @property
    def todo_items(self):
        return [TodoItem(summary=f"{r['co']}: {r['gdzie']}", uid=str(i), status=TodoItemStatus.NEEDS_ACTION)
                for i, r in enumerate(self._lista())]

    async def async_create_todo_item(self, item: TodoItem) -> None:
        co, _, gdzie = (item.summary or "").partition(":")
        self._lista().append({"co": co.strip(), "gdzie": gdzie.strip() or "?", "kiedy": dt_util.now().isoformat(timespec="minutes")})
        _save(self.hass)

    async def async_update_todo_item(self, item: TodoItem) -> None:
        lst = self._lista()
        i = int(item.uid)
        if item.status == TodoItemStatus.COMPLETED:
            lst.pop(i)
        else:
            co, _, gdzie = (item.summary or "").partition(":")
            lst[i].update(co=co.strip(), gdzie=gdzie.strip() or lst[i]["gdzie"])
        _save(self.hass)

    async def async_delete_todo_items(self, uids: list[str]) -> None:
        lst = self._lista()
        for i in sorted((int(u) for u in uids), reverse=True):
            lst.pop(i)
        _save(self.hass)


class Przypomnienia(DuchEncja, TodoListEntity):
    _attr_supported_features = TodoListEntityFeature.DELETE_TODO_ITEM | TodoListEntityFeature.UPDATE_TODO_ITEM

    def __init__(self, eng) -> None:
        super().__init__(eng, "lista_przypomnien", "🐟 Przypomnienia przy wyjściu i powrocie", "mdi:door-open")

    def _lista(self):
        return _st(self.hass).setdefault("przypomnienia_zdarzen", [])

    @property
    def todo_items(self):
        out = []
        for i, p in enumerate(self._lista()):
            kto = self.hass.states.get(p["osoba"]).name if p.get("osoba") and self.hass.states.get(p["osoba"]) else "ktoś"
            gdy = "gdy wyjdzie" if p["zdarzenie"] == "wyjscie" else "gdy wróci"
            out.append(TodoItem(summary=p["tekst"], uid=str(i), description=f"{kto}, {gdy}",
                                status=TodoItemStatus.NEEDS_ACTION))
        return out

    async def async_update_todo_item(self, item: TodoItem) -> None:
        lst = self._lista()
        if item.status == TodoItemStatus.COMPLETED:
            lst.pop(int(item.uid))
        else:
            lst[int(item.uid)]["tekst"] = item.summary
        _save(self.hass)

    async def async_delete_todo_items(self, uids: list[str]) -> None:
        lst = self._lista()
        for i in sorted((int(u) for u in uids), reverse=True):
            lst.pop(i)
        _save(self.hass)


class Pamiec(DuchEncja, TodoListEntity):
    _attr_supported_features = TodoListEntityFeature.UPDATE_TODO_ITEM | TodoListEntityFeature.DELETE_TODO_ITEM

    def __init__(self, eng) -> None:
        super().__init__(eng, "lista_pamieci", "🧠 Co Duch pamięta", "mdi:brain")

    @property
    def todo_items(self):
        return [TodoItem(summary=f["text"], uid=f["id"], description=f"o: {f['who']}",
                         status=TodoItemStatus.NEEDS_ACTION) for f in self.engine.memory.data.get("facts", [])]

    def _schowaj(self, uids) -> None:
        m = self.engine.memory
        off = m.data.setdefault("facts_off", [])
        for f in [f for f in m.data["facts"] if f["id"] in uids]:
            m.data["facts"].remove(f)
            off.append(f)
        m.save()
        async_dispatcher_send(self.hass, SIGNAL_UPDATED)

    async def async_update_todo_item(self, item: TodoItem) -> None:
        if item.status == TodoItemStatus.COMPLETED:
            self._schowaj({item.uid})  # odhaczone = zapomnij (do przywrócenia)
        else:
            for f in self.engine.memory.data["facts"]:
                if f["id"] == item.uid:
                    f["text"] = item.summary
            self.engine.memory.save()

    async def async_delete_todo_items(self, uids: list[str]) -> None:
        self._schowaj(set(uids))
