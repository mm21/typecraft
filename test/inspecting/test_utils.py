"""
Tests for inspecting utilities.
"""

from typing import Any, Protocol

from pytest import raises

from typecraft.inspecting.utils import robust_issubclass


class NameProtocol(Protocol):
    name: str


class Named:
    name: str


def test_robust_issubclass():
    """
    Test subclass check with a single class, tuple of classes, and protocols with
    non-method members.
    """
    assert robust_issubclass(bool, int)
    assert not robust_issubclass(str, int)

    assert robust_issubclass(bool, (str, int))
    assert not robust_issubclass(float, (str, int))

    assert robust_issubclass(Named, NameProtocol)
    assert not robust_issubclass(int, NameProtocol)
    assert robust_issubclass(Named, (int, NameProtocol))


def test_robust_issubclass_invalid():
    """
    Test passing arguments which aren't classes.
    """
    not_class: Any = "int"

    with raises(TypeError, match="arg 1 must be a class: int"):
        robust_issubclass(not_class, int)

    for arg in (not_class, (int, not_class)):
        with raises(TypeError, match="arg 2 must be a class or tuple of classes"):
            robust_issubclass(int, arg)
