"""
Layer to map TOML files (via `tomlkit`) to/from dataclasses.
"""

from __future__ import annotations

import datetime
from abc import ABC, abstractmethod
from collections.abc import Iterable, MutableMapping, MutableSequence
from functools import cached_property
from pathlib import Path
from typing import (
    Any,
    Self,
    cast,
    overload,
)

import tomlkit
from tomlkit import TOMLDocument
from tomlkit.items import (
    AoT,
    Array,
    Bool,
    Date,
    DateTime,
    Float,
    InlineTable,
    Integer,
    Item,
    String,
    Table,
    Time,
    Trivia,
)

from ..converting.converter.type import MatchSpec
from ..converting.validator import ValidationParams
from ..inspecting.generics import extract_arg
from ..model.base import BaseModel, ModelConfig
from ..model.fields import FieldInfo
from ..model.methods import ValidationInfo, field_validator, type_validators
from ..validating import TypeValidator, ValidationFrame

__all__ = [
    "BaseDocument",
    "BaseTable",
    "BaseInlineTable",
    "ArrayItemType",
    "ArrayWrapper",
    "AoTWrapper",
]

type BuiltinType = (
    str | int | float | bool | datetime.date | datetime.time | datetime.datetime
)

type TomlkitArrayItemType = (
    String | Integer | Float | Bool | Date | Time | DateTime | InlineTable | Array
)

type ArrayItemType = BuiltinType | TomlkitArrayItemType | BaseInlineTable | ArrayWrapper
"""
Types which can be used as array items.
"""

type ItemType = Item | BaseTomlWrapper
"""
Types which can be normalized to a tomlkit item.
"""


class BaseTomlWrapper[TomlkitT](ABC):
    """
    Base wrapper for a class from `tomlkit`, providing additional features like mapping
    to/from dataclasses.
    """

    _tomlkit_obj: TomlkitT | None = None
    """
    Corresponding object from `tomlkit`, either extracted upon load or newly created.
    """

    @property
    def tomlkit_obj(self) -> TomlkitT:
        """
        Get tomlkit object, creating it if it doesn't exist.
        """
        if self._tomlkit_obj is None:
            self._set_tomlkit_obj(self._create_tomlkit_obj())
        assert self._tomlkit_obj is not None
        return self._tomlkit_obj

    @abstractmethod
    def _create_tomlkit_obj(self) -> TomlkitT:
        """
        Create corresponding tomlkit object.
        """
        ...

    @abstractmethod
    def _propagate_tomlkit_obj(self, tomlkit_obj: TomlkitT):
        """
        Propagate this wrapper's state to newly created tomlkit object.
        """
        ...

    @classmethod
    def _finalize_obj(
        cls,
        tomlkit_obj: TomlkitT,
        obj: Self,
    ) -> Self:
        assert isinstance(tomlkit_obj, cls._get_tomlkit_cls())
        obj._set_tomlkit_obj(tomlkit_obj, bypass_propagate=True)
        return obj

    @classmethod
    def _get_tomlkit_cls(cls) -> type[TomlkitT]:
        """
        Get corresponding tomlkit class.
        """
        tomlkit_cls = extract_arg(cls, BaseTomlWrapper, "TomlkitT")
        return tomlkit_cls

    @cached_property
    def _tomlkit_cls(self) -> type[TomlkitT]:
        return type(self)._get_tomlkit_cls()

    def _set_tomlkit_obj(self, tomlkit_obj: TomlkitT, bypass_propagate: bool = False):
        """
        Set tomlkit object, ensuring it has not already been set.
        """
        assert isinstance(tomlkit_obj, self._tomlkit_cls)
        assert self._tomlkit_obj is None, f"tomlkit_obj has already been set on {self}"
        self._tomlkit_obj = tomlkit_obj

        if not bypass_propagate:
            self._propagate_tomlkit_obj(tomlkit_obj)


class BaseContainerWrapper[TomlkitT: MutableMapping[str, Any]](
    BaseModel, BaseTomlWrapper[TomlkitT]
):
    """
    Base container for items in a document or table. Upon reading a TOML file via
    `tomlkit`, coerces values from `tomlkit` types to the corresponding type in this
    package.

    Only primitives (`str`, `int`, `float`, `bool`, `date`, `time`, `datetime`),
    `tomlkit` item types, and `tomlkit` wrapper types are allowed as fields.
    """

    model_config = ModelConfig(validate_on_assignment=True)

    @type_validators
    @classmethod
    def _get_validators(cls) -> tuple[TypeValidator[Any, Any], ...]:
        return VALIDATORS

    @field_validator(mode="before")
    def _validate_field(self, value: object, info: ValidationInfo) -> object:
        value_ = _normalize_value(value) if value is not None else None

        # if applicable, propagate to wrapped tomlkit object
        if self._tomlkit_obj is not None:
            self._propagate_field(self._tomlkit_obj, info.field_info, value_)

        return value_

    @classmethod
    def _from_tomlkit_obj(
        cls,
        tomlkit_obj: TomlkitT,
    ) -> Self:
        obj = cls.model_validate(tomlkit_obj, params=ValidationParams(by_alias=True))
        return cls._finalize_obj(tomlkit_obj, obj)

    def _propagate_tomlkit_obj(self, tomlkit_obj: TomlkitT):
        for name, field_info in self.model_fields.items():
            self._propagate_field(tomlkit_obj, field_info, getattr(self, name))

    def _propagate_field(
        self, tomlkit_obj: TomlkitT, field_info: FieldInfo, value: Any
    ):
        """
        Propagate field to this container's tomlkit object.
        """
        field_name = field_info.get_name(by_alias=True)

        if value is None:
            # propagate delete
            if field_name in tomlkit_obj:
                del tomlkit_obj[field_name]
        else:
            # propagate item
            tomlkit_obj[field_name] = _normalize_item(value)


class BaseDocument(BaseContainerWrapper[TOMLDocument]):
    """
    Abstracts a TOML document.

    Saves the parsed `TOMLDocument` upon loading so it can be updated upon storing,
    preserving item attributes like whether arrays are multiline.
    """

    @classmethod
    def load(cls, file: Path, /) -> Self:
        """
        Load this document from a file.
        """
        assert file.is_file()
        return cls.loads(file.read_text())

    @classmethod
    def loads(cls, string: str, /) -> Self:
        return cls._from_tomlkit_obj(tomlkit.loads(string))

    def dump(self, file: Path, /):
        file.write_text(self.dumps())

    def dumps(self) -> str:
        return tomlkit.dumps(self.tomlkit_obj)

    def _create_tomlkit_obj(self) -> TOMLDocument:
        return TOMLDocument()


class BaseTable(BaseContainerWrapper[Table]):
    """
    Abstracts a table with nested primitive types or other tables.
    """

    def _create_tomlkit_obj(self) -> Table:
        return tomlkit.table()


class BaseInlineTable(BaseContainerWrapper[InlineTable]):
    """
    Abstracts an inline table with nested primitive types.
    """

    def _create_tomlkit_obj(self) -> InlineTable:
        return tomlkit.inline_table()


class BaseArrayWrapper[TomlkitT: list, ItemT: ArrayItemType | BaseTable](
    MutableSequence[ItemT], BaseTomlWrapper[TomlkitT]
):
    """
    Base array of either primitive types or tables.
    """

    _item_cls: type[Item] = Item
    """
    Type of tomlkit items which can be contained in the tomlkit object.
    """

    __list: list[ItemType]
    """
    List of ItemT values normalized to tomlkit objects or wrappers.
    """

    def __init__(self, iterable: Iterable[ItemT] = (), /):
        self.__list = []
        if iterable:
            self += iterable

    @overload
    def __getitem__(self, index: int) -> ItemT: ...

    @overload
    def __getitem__(self, index: slice) -> list[ItemT]: ...

    def __getitem__(self, index: int | slice) -> ItemT | list[ItemT]:
        return cast(ItemT | list[ItemT], self.__list[index])

    @overload
    def __setitem__(self, index: int, value: ItemT): ...

    @overload
    def __setitem__(self, index: slice, value: Iterable[ItemT]): ...

    def __setitem__(self, index: int | slice, value: ItemT | Iterable[ItemT]):
        if isinstance(index, int):
            value_ = _normalize_value(value)
            self.__list[index] = value_
            if self._tomlkit_obj is not None:
                self._tomlkit_obj[index] = _normalize_item(value_)
        else:
            assert isinstance(index, slice)
            assert isinstance(value, Iterable)
            self.__set_slice(index, _normalize_values(value))

    def __delitem__(self, index: int | slice):
        del self.__list[index]
        if self._tomlkit_obj is not None:
            del self._tomlkit_obj[index]

    def __len__(self) -> int:
        return len(self.__list)

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}({list(self)})"

    def __eq__(self, other: Any) -> bool:
        return list(self) == other

    def insert(self, index: int, value: ItemT):
        value_ = _normalize_value(value)
        self.__list.insert(index, value_)
        if self._tomlkit_obj is not None:
            self._tomlkit_obj.insert(index, _normalize_item(value_))

    @staticmethod
    @abstractmethod
    def _get_item_values(tomlkit_obj: TomlkitT) -> list[Any]:
        """
        Get contained tomlkit objects from this tomlkit object.
        """
        ...

    @classmethod
    def _from_tomlkit_obj_with_frame(
        cls,
        tomlkit_obj: TomlkitT,
        frame: ValidationFrame,
    ) -> Self:
        assert len(frame.target_annotation.arg_annotations) == 1
        item_type = frame.target_annotation.arg_annotations[0]

        # get items and validate
        items = cls._get_item_values(tomlkit_obj)
        validated_items = [
            frame.recurse(o, i, target_annotation=item_type)
            for i, o in enumerate(items)
        ]

        # TODO: handle ErrorSentinel objects
        obj = cls(cast(list[ItemT], validated_items))
        return cls._finalize_obj(tomlkit_obj, obj)

    def _propagate_tomlkit_obj(self, tomlkit_obj: TomlkitT):
        assert len(tomlkit_obj) == 0
        tomlkit_obj.extend(_normalize_items(self.__list))

    def __set_slice(self, index: slice, values: list[ItemType]):
        """
        Assign normalized values to a slice, leaving this wrapper and its tomlkit object
        unchanged if any are invalid.
        """
        if self._tomlkit_obj is None:
            self.__list[index] = values
            return

        items = _normalize_items(values)
        for item in items:
            if not isinstance(item, self._item_cls):
                raise ValueError(
                    f"Expected item of type {self._item_cls}, got {type(item)}"
                )

        # raises ValueError if length doesn't match that of an extended slice
        start, stop, step = index.indices(len(self.__list))
        self.__list[index] = values

        # assign individual items, as tomlkit arrays don't support slices; this also
        # preserves formatting of replaced items
        indices = range(start, stop, step)
        for i, item in zip(indices, items, strict=False):
            self._tomlkit_obj[i] = item

        # remove excess items or insert additional ones
        if len(items) < len(indices):
            del self._tomlkit_obj[start + len(items) : stop]
        for i in range(len(indices), len(items)):
            self._tomlkit_obj.insert(start + i, items[i])


class ArrayWrapper[ItemT: ArrayItemType](BaseArrayWrapper[Array, ItemT]):
    """
    Array of primitive types.
    """

    def _create_tomlkit_obj(self) -> Array:
        return Array([], Trivia())

    @staticmethod
    def _get_item_values(tomlkit_obj: Array) -> list[Any]:
        return tomlkit_obj.value


class AoTWrapper[ItemT: BaseTable](BaseArrayWrapper[AoT, ItemT]):
    """
    Array of (non-inline) tables.
    """

    _item_cls = Table

    def _create_tomlkit_obj(self) -> AoT:
        return AoT([])

    @staticmethod
    def _get_item_values(tomlkit_obj: AoT) -> list[Any]:
        return tomlkit_obj.body


def _normalize_value(value: Any) -> ItemType:
    """
    Normalize value to `BaseTomlWrapper` or tomlkit item.
    """
    if isinstance(value, (BaseTomlWrapper, Item)):
        return value
    else:
        return tomlkit.item(value)


def _normalize_values(values: Iterable[Any]) -> list[ItemType]:
    """
    Normalize values to `BaseTomlWrapper`s or items.
    """
    return [_normalize_value(v) for v in values]


def _normalize_item(obj: ItemType) -> Item:
    """
    Normalize object to tomlkit item.
    """
    if isinstance(obj, BaseTomlWrapper):
        return obj.tomlkit_obj
    else:
        assert isinstance(obj, Item)
        return obj


def _normalize_items(objs: Iterable[ItemType]) -> list[Item]:
    """
    Normalize objects to tomlkit items.
    """
    return [_normalize_item(o) for o in objs]


def validate_table(obj: Any, frame: ValidationFrame) -> BaseTable | BaseInlineTable:
    type_ = frame.target_annotation.concrete_type
    assert issubclass(type_, (BaseTable, BaseInlineTable))
    return type_._from_tomlkit_obj(obj)


def validate_array(obj: Any, frame: ValidationFrame) -> ArrayWrapper | AoTWrapper:
    type_ = frame.target_annotation.concrete_type
    assert issubclass(type_, (ArrayWrapper, AoTWrapper))
    return type_._from_tomlkit_obj_with_frame(obj, frame)


VALIDATORS = (
    TypeValidator(
        Table,
        BaseTable,
        func=validate_table,
        match_spec=MatchSpec(narrowable_target=True),
    ),
    TypeValidator(
        InlineTable,
        BaseInlineTable,
        func=validate_table,
        match_spec=MatchSpec(narrowable_target=True),
    ),
    TypeValidator(Array, ArrayWrapper, func=validate_array),
    TypeValidator(AoT, AoTWrapper, func=validate_array),
)
