#  Copyright (c) 2015-2018 Cisco Systems, Inc.  # noqa: D100
#
#  Permission is hereby granted, free of charge, to any person obtaining a copy
#  of this software and associated documentation files (the "Software"), to
#  deal in the Software without restriction, including without limitation the
#  rights to use, copy, modify, merge, publish, distribute, sublicense, and/or
#  sell copies of the Software, and to permit persons to whom the Software is
#  furnished to do so, subject to the following conditions:
#
#  The above copyright notice and this permission notice shall be included in
#  all copies or substantial portions of the Software.
#
#  THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
#  IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
#  FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
#  AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
#  LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING
#  FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER
#  DEALINGS IN THE SOFTWARE.
from __future__ import annotations

from typing import TYPE_CHECKING, cast

import pytest

from molecule.model import schema_v3


if TYPE_CHECKING:
    from molecule.types import ConfigData


@pytest.mark.parametrize(
    "config",
    ["_model_platforms_delegated_section_data"],  # noqa: PT007
    indirect=True,
)
def test_platforms_delegated(config):  # type: ignore[no-untyped-def]  # noqa: ANN201, D103
    assert not schema_v3.validate(config)


@pytest.mark.parametrize(
    "config",
    ["_model_platforms_valid_relaxed_section_data"],  # noqa: PT007
    indirect=True,
)
def test_platforms_valid_relaxed(config):  # type: ignore[no-untyped-def]  # noqa: ANN201, D103
    # A fully-specified platform (name, groups, children as a list, a network
    # entry) with the relaxed command/cpus/memory types must validate cleanly.
    assert not schema_v3.validate(config)


@pytest.mark.parametrize(
    "config",
    ["_model_platforms_invalid_children_section_data"],  # noqa: PT007
    indirect=True,
)
def test_platforms_invalid_children(config):  # type: ignore[no-untyped-def]  # noqa: ANN201, D103
    # Guards the platforms.items $ref against regressing to an open object:
    # children must be a list, here an int (name set so it is the only fault).
    assert schema_v3.validate(config)


@pytest.mark.parametrize(
    "driver",
    (None, "default", "molecule-custom", "docker", "podman", "containers"),
)
@pytest.mark.parametrize(
    "settings",
    (
        {"volumes": [{"device_name": "/dev/sdf", "ebs": {"volume_size": 20}}]},
        {"networks": {"private": {}}},
    ),
    ids=("block-volume", "network-map"),
)
def test_driver_specific_platform_settings(driver: str | None, settings: dict[str, object]) -> None:
    """Only container drivers require their volume and network formats.

    Args:
        driver: Name of the driver in the scenario, if any.
        settings: Platform settings to validate.
    """
    config = cast("ConfigData", {"platforms": [{"name": "instance", **settings}]})
    if driver is not None:
        config["driver"] = {"name": driver}

    errors = schema_v3.validate(config)
    if driver in {"docker", "podman", "containers"}:
        assert len(errors) == 1
        assert errors[0].startswith(f"$.platforms[0].{next(iter(settings))}")
    else:
        assert not errors


@pytest.mark.parametrize(
    ("declared", "override", "valid"),
    (
        ("default", None, True),
        ("default", "default", True),
        ("default", "molecule-custom", True),
        ("default", "docker", False),
        ("default", "podman", False),
        ("default", "containers", False),
        ("docker", "default", True),
        ("docker", "podman", False),
    ),
)
def test_driver_override_platform_settings(
    declared: str,
    override: str | None,
    valid: bool,  # noqa: FBT001
) -> None:
    """A driver from the command line gets the container checks too.

    Args:
        declared: Name of the driver in the scenario.
        override: Name of the driver from the command line, if any.
        valid: Whether the platform settings should pass.
    """
    config = cast(
        "ConfigData",
        {
            "driver": {"name": declared},
            "platforms": [{"name": "instance", "volumes": [{"device_name": "/dev/sdf"}]}],
        },
    )

    errors = schema_v3.validate(config, override)

    if valid:
        assert not errors
    else:
        assert len(errors) == 1
        assert errors[0].startswith("$.platforms[0].volumes[0]")
