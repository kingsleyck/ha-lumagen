"""Power switch state follows the processor, not the service call."""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import pytest

from custom_components.lumagen.client import LumagenState
from custom_components.lumagen.switch import SWITCH_ENTITIES, LumagenSwitchEntity


def _entity(key: str, *, state: LumagenState | None = None) -> LumagenSwitchEntity:
    desc = next(item for item in SWITCH_ENTITIES if item.key == key)
    entity = LumagenSwitchEntity.__new__(LumagenSwitchEntity)
    entity.entity_description = desc
    entity._optimistic_state = None
    entity._attr_is_on = None
    entity._attr_available = False
    entity.coordinator = SimpleNamespace(
        last_update_success=True,
        data=state if state is not None else LumagenState(),
    )  # type: ignore[assignment]
    entity.writes: list[bool | None] = []

    def _write() -> None:
        entity.writes.append(entity._attr_is_on)

    entity.async_write_ha_state = _write  # type: ignore[method-assign]
    return entity


class TestPowerSwitchAvailability:
    def test_power_is_unavailable_when_connected_without_power_reply(self):
        state = LumagenState(connected=True, power=None)
        entity = _entity("power", state=state)
        entity._update_attrs()
        assert entity.available is False

    def test_power_is_unavailable_when_disconnected(self):
        state = LumagenState(connected=False, power=False)
        entity = _entity("power", state=state)
        entity._update_attrs()
        assert entity.available is False

    def test_power_moves_to_off_or_on_after_real_power_reply(self):
        state = LumagenState(connected=True, power=False)
        entity = _entity("power", state=state)
        entity._update_attrs()
        assert entity.available is True
        assert entity.is_on is False

        state.power = True
        entity._update_attrs()
        assert entity.available is True
        assert entity.is_on is True

    def test_power_docstring_does_not_claim_unknown_until_answer(self):
        doc = LumagenSwitchEntity._writes_optimistic_state.__doc__ or ""
        assert "unknown" not in doc.lower()


class TestPowerSwitch:
    @pytest.mark.anyio
    async def test_power_does_not_publish_before_the_command(self):
        entity = _entity("power")
        seen: list[bool | None] = []

        async def _command(_coordinator: object) -> None:
            seen.append(entity._optimistic_state)

        entity.entity_description = replace(
            entity.entity_description,
            turn_on_fn=_command,
            turn_off_fn=_command,
        )
        await entity.async_turn_on()
        await entity.async_turn_off()
        assert seen == [None, None]
        assert entity.writes == []

    @pytest.mark.anyio
    async def test_auto_aspect_still_publishes_optimistic_state(self):
        entity = _entity("auto_aspect")

        async def _command(_coordinator: object) -> None:
            return None

        entity.entity_description = replace(
            entity.entity_description,
            turn_on_fn=_command,
            turn_off_fn=_command,
        )
        await entity.async_turn_off()
        assert entity._optimistic_state is False
        assert entity.writes == [False]


class TestPowerSwitchFailure:
    @pytest.mark.anyio
    async def test_power_command_failure_does_not_claim_off(self):
        entity = _entity("power")

        async def _command(_coordinator: object) -> None:
            raise ConnectionError("down")

        entity.entity_description = replace(
            entity.entity_description,
            turn_off_fn=_command,
        )
        entity._update_attrs = lambda: None  # type: ignore[method-assign]
        with pytest.raises(ConnectionError):
            await entity.async_turn_off()
        assert entity._optimistic_state is None
