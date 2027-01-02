"""
Test end-to-end validation via APIs.
"""

from collections import ChainMap, deque
from collections.abc import Generator, Iterable, Iterator, Mapping
from types import MappingProxyType, NoneType
from typing import Annotated, Any, Literal

from pytest import raises

from typecraft.converting.builtin_converters import (
    DICT_VALIDATOR,
    FROZENSET_VALIDATOR,
    LIST_VALIDATOR,
    SET_VALIDATOR,
    TUPLE_VALIDATOR,
)
from typecraft.exceptions import ValidationError
from typecraft.validating import (
    TypeValidator,
    TypeValidatorRegistry,
    normalize_to_list,
    validate,
)

from ..converters import FLOAT_VALIDATOR, INT_VALIDATOR, STR_VALIDATOR


class IntList(list[int]):
    """
    List subclass with int type parameter.
    """


class IntStrDict(dict[int, str]):
    """
    Dict subclass with int, str type parameters.
    """


class IntTuple(tuple[int, ...]):
    """
    Tuple subclass with int type parameter.
    """


class IntSet(set[int]):
    """
    Set subclass with int type parameter.
    """


class IntFrozenSet(frozenset[int]):
    """
    Frozen set subclass with int type parameter.
    """


type StrFloatType = str | float

type ListUnionType = list[bytes] | list[int]

type RecursiveType = list[RecursiveType] | int


class MyInt(int):
    pass


class MyList[T](list[T]):
    pass


class MyDict[K, V](dict[K, V]):
    pass


def test_valid():
    """
    Test with no conversions: the validated type should be the same object as the input
    type.
    """

    # literal values
    assert validate(True, Literal[True]) is True
    assert validate(True, str | Literal[True]) is True
    assert validate(None, None) is None
    assert validate(None, NoneType) is None
    assert validate(None, int | None) is None
    assert validate("def", Literal["abc", "def", "ghi"]) == "def"

    # builtin list type
    obj = [0, 1, 2]
    result = validate(obj, list[int])
    assert result is obj


def test_invalid():
    """
    Test with no conversions: validation should raise an error.
    """

    with raises(ValidationError) as exc_info:
        _ = validate([1, 2, "3"], list[str | float])

    assert len(exc_info.value.errors) == 2
    assert (
        str(exc_info.value)
        == """\
2 validation errors for list[str | float]
[0]=1: int -> str | float: TypeError
  Errors during union member conversion:
    str: No matching converters
    float: No matching converters
[1]=2: int -> str | float: TypeError
  Errors during union member conversion:
    str: No matching converters
    float: No matching converters"""
    )

    # IntConverter is provided but "1.5" is not a valid integer in any base
    with raises(ValidationError) as exc_info:
        _ = validate(["1.5", "2.5"], list[int], INT_VALIDATOR)

    assert len(exc_info.value.errors) == 2
    assert (
        str(exc_info.value)
        == """\
2 validation errors for list[int]
[0]=1.5: str -> int: ValueError
  TypeValidator(str | bytes | bytearray[narrowable] -> int[!narrowable][widenable]) failed: invalid literal for int() with base 0: '1.5'
[1]=2.5: str -> int: ValueError
  TypeValidator(str | bytes | bytearray[narrowable] -> int[!narrowable][widenable]) failed: invalid literal for int() with base 0: '2.5'"""
    )

    with raises(ValidationError) as exc_info:
        _ = validate(0, str | bool)

    assert len(exc_info.value.errors) == 1
    assert (
        str(exc_info.value)
        == """\
1 validation error for str | bool
<root>=0: int -> str | bool: TypeError
  Errors during union member conversion:
    str: No matching converters
    bool: No matching converters"""
    )

    with raises(ValidationError) as exc_info:
        _ = validate("abc", Literal["def", "ghi"])

    assert len(exc_info.value.errors) == 1
    assert (
        str(exc_info.value)
        == """\
1 validation error for typing.Literal['def', 'ghi']
<root>=abc: str -> typing.Literal['def', 'ghi']: TypeError
  No matching converters"""
    )


def test_nested_invalid():
    """
    Test nested invalid types.
    """

    with raises(ValidationError) as exc_info:
        _ = validate([0, 1, 2], MyList[MyInt], TypeValidator(list, MyList))

    assert (
        str(exc_info.value)
        == """\
3 validation errors for test.validating.test_validate.MyList[test.validating.test_validate.MyInt]
[0]=0: int -> MyInt: TypeError
  No matching converters
[1]=1: int -> MyInt: TypeError
  No matching converters
[2]=2: int -> MyInt: TypeError
  No matching converters"""
    )


def test_conversion():

    # list[str | int] -> list[int]: str coerced to int via IntConverter
    result = validate(["1", "2", 3], list[int], INT_VALIDATOR)
    assert result == [1, 2, 3]

    # hex string via IntConverter (base-0 auto-detects 0x prefix)
    result = validate(["0xff", "0b11", "42"], list[int], INT_VALIDATOR)
    assert result == [255, 3, 42]

    # list[tuple[str]] -> list[list[int]]
    obj: Any = [("1", "2"), ("3", "4")]
    result = validate(obj, list[list[int]], INT_VALIDATOR, LIST_VALIDATOR)
    assert result == [[1, 2], [3, 4]]

    # list[str] -> tuple[int, str]
    obj = ["1", "2"]
    result = validate(obj, tuple[int, str], INT_VALIDATOR, TUPLE_VALIDATOR)
    assert result == (1, "2")

    # list[int] -> tuple[str, ...]
    obj = [1, 2]
    result = validate(obj, tuple[str, ...], STR_VALIDATOR, TUPLE_VALIDATOR)
    assert result == ("1", "2")

    # list[list[tuple[str, str]]] -> list[list[list[int]]]
    obj = [[("1", "2"), ("3", "4")], [("5", "6")]]
    result = validate(
        obj,
        list[list[list[int]]],
        INT_VALIDATOR,
        LIST_VALIDATOR,
    )
    assert result == [[[1, 2], [3, 4]], [[5, 6]]]

    # dict[int, list[str]] -> dict[str, list[int]]
    obj = {1: ["1", "2"], 2: ["3", "4"]}
    result = validate(
        obj,
        dict[str, list[int]],
        INT_VALIDATOR,
        STR_VALIDATOR,
    )
    assert result == {"1": [1, 2], "2": [3, 4]}

    # list[int] -> set[str]
    obj = [1, 2, 3, 2, 1]
    result = validate(obj, set[str], STR_VALIDATOR, SET_VALIDATOR)
    assert result == {"1", "2", "3"}

    # str -> int | float  (IntConverter fails for "1.5", FloatConverter succeeds)
    obj = "1.5"
    result = validate(obj, int | float, FLOAT_VALIDATOR)
    assert result == 1.5

    # annotated type
    obj = ["1", "2", "3"]
    result = validate(
        obj,
        Annotated[list[int], "positive integers"],
        INT_VALIDATOR,
    )
    assert result == [1, 2, 3]

    # range -> list[int]
    obj = range(3)
    result = validate(obj, list[int], LIST_VALIDATOR)
    assert result == [0, 1, 2]

    # generator -> list[int]
    def gen() -> Generator[int, None, None]:
        yield from range(3)

    obj = gen()
    result = validate(obj, list[int], LIST_VALIDATOR)
    assert result == [0, 1, 2]

    # generator -> tuple[int, int, int]
    obj = gen()
    result = validate(obj, tuple[int, int, int], TUPLE_VALIDATOR)
    assert result == (0, 1, 2)


def test_collection_subclass():
    """
    Test subclass of list and dict with extraction of type param.
    """
    obj: Any = IntList([0, 1, 2])
    result: Any = validate(obj, IntList)
    assert result is obj

    with raises(ValidationError) as exc_info:
        obj = IntList([0, 1, "2"])  # type: ignore
        _ = validate(obj, IntList)

    assert len(exc_info.value.errors) == 1
    assert (
        str(exc_info.value)
        == """\
1 validation error for IntList
[2]=2: str -> int: TypeError
  No matching converters"""
    )

    obj = [0, 1, 2]
    result = validate(obj, IntList, TypeValidator(list, IntList))
    assert isinstance(result, IntList)
    assert result == [0, 1, 2]

    obj = [0, 1, "2"]
    result = validate(
        obj,
        IntList,
        TypeValidator(list, IntList),
        INT_VALIDATOR,
    )
    assert isinstance(result, IntList)
    assert result == [0, 1, 2]

    obj = IntStrDict({0: "a"})
    result = validate(obj, IntStrDict)
    assert result is obj

    obj = {0: "a"}
    result = validate(obj, IntStrDict, TypeValidator(dict, IntStrDict))
    assert isinstance(result, IntStrDict)
    assert result == {0: "a"}

    obj = {"0": "a"}
    result = validate(
        obj,
        IntStrDict,
        TypeValidator(dict, IntStrDict),
        INT_VALIDATOR,
    )
    assert isinstance(result, IntStrDict)
    assert result == {0: "a"}


def test_generic_subclass():
    """
    Test generic subclasses of builtins.
    """

    # custom list type
    obj: Any = MyList([0, 1, 2])
    result: Any = validate(obj, MyList[int])
    assert result is obj

    result = validate(obj, list[int])
    assert result is obj

    # custom dict type
    obj = MyDict({0: "a"})
    result = validate(obj, MyDict[int, str])
    assert result is obj

    result = validate(obj, dict[int, str])
    assert result is obj


def test_normalize_to_list():
    """
    Verify normalizing to list.
    """

    obj1 = [1, 2, "3"]
    obj2 = 1

    norm_obj1 = normalize_to_list(obj1, str, STR_VALIDATOR)
    assert norm_obj1 == ["1", "2", "3"]

    norm_obj2 = normalize_to_list(obj2, str, STR_VALIDATOR)
    assert norm_obj2 == ["1"]


def test_collection_subclass_construct():
    """
    Test conversion to subclasses of each collection type.
    """
    for source, target, expected in (
        (["1", 2], IntTuple, IntTuple((1, 2))),
        (["1", 2], IntSet, IntSet({1, 2})),
        (["1", 2], IntFrozenSet, IntFrozenSet({1, 2})),
    ):
        result = validate(source, target, TypeValidator(list, target), INT_VALIDATOR)
        assert type(result) is target
        assert result == expected


def test_collection_subclass_no_construct():
    """
    Test that an instance of a collection subclass with invalid items isn't converted
    without a validator to construct a new one.
    """
    objs: tuple[Any, ...] = (
        IntList([0, "1"]),  # type: ignore
        IntTuple((0, "1")),  # type: ignore
        IntSet({0, "1"}),  # type: ignore
        IntStrDict({"0": "a"}),  # type: ignore
    )
    for obj in objs:
        target = type(obj)
        with raises(ValidationError) as exc_info:
            validate(obj, target, INT_VALIDATOR)

        assert len(exc_info.value.errors) == 1
        assert (
            str(exc_info.value.errors[0].exc)
            == f"Cannot construct instance of target type {target}; create a custom converter for it"
        )


def test_collection_invalid_items():
    """
    Test errors for invalid items in each collection type.
    """
    cases: tuple[tuple[Any, Any], ...] = (
        ((0, "1"), tuple[int, ...]),
        ({0, "1"}, set[int]),
        ({0: "1"}, dict[int, int]),
    )
    for obj, target in cases:
        with raises(ValidationError) as exc_info:
            validate(obj, target)

        assert [e.obj for e in exc_info.value.errors] == ["1"]


def test_tuple():
    """
    Test tuples which are already valid, and those with the wrong length.
    """
    obj = (1, "a")
    assert validate(obj, tuple[int, str]) is obj

    with raises(ValidationError, match="Tuple length mismatch: expected 2 from target"):
        validate((1, "a", 2), tuple[int, str])


def test_nested_union():
    """
    Test selecting the matching type from a union nested via type alias.
    """
    assert validate([1, "a", 1.5], list[int | StrFloatType]) == [1, "a", 1.5]


def test_union_member_selection():
    """
    Test that the first union member for which the whole object is valid is selected.
    """
    cases: tuple[tuple[Any, Any], ...] = (
        ([1], list[str] | list[int]),
        ({"a": 1}, dict[str, str] | dict[str, int]),
        ({1}, set[str] | set[int]),
        (frozenset({1}), frozenset[str] | frozenset[int]),
        ((1,), tuple[str, ...] | tuple[int, ...]),
        ((1, 2), tuple[int] | tuple[int, int]),
        ([1], list[str] | list[int] | None),
        (None, list[str] | list[int] | None),
        ([1], list[str] | ListUnionType),
        ([1.5], ListUnionType | list[float]),
        ([[1]], list[list[str] | list[int]]),
        ([[1], ["a"]], list[list[str]] | list[list[str] | list[int]]),
        # empty collections are valid for any member
        ([], list[str] | list[int]),
        # bool is also an int
        (True, int | bool),
        ([True], list[str] | list[int] | list[bool]),
    )
    for obj, target in cases:
        assert validate(obj, target) is obj

        # already valid, so not converted to an earlier member
        assert validate(obj, target, STR_VALIDATOR) is obj


def test_union_member_selection_conversion():
    """
    Test that the first matching member is used if the object isn't valid for any.
    """
    target: Any = list[str] | list[int]
    assert validate([1, "a"], target, STR_VALIDATOR) == ["1", "a"]

    with raises(ValidationError) as exc_info:
        validate([1, "a"], target)
    assert [e.path for e in exc_info.value.errors] == ["[0]"]


def test_union_member_selection_cycle():
    """
    Test that an object containing itself raises an error if it matches multiple
    members.
    """
    obj: list[Any] = []
    obj.append(obj)

    with raises(ValidationError, match="Already processed object"):
        validate(obj, RecursiveType | list[str])


def test_unspecified_item_type():
    """
    Test that items can be of any type if not specified by the target type.
    """
    objs: tuple[tuple[Any, Any], ...] = (
        ([1, "a"], list),
        ((1, "a"), tuple),
        ({1, "a"}, set),
        (frozenset({1, "a"}), frozenset),
        ({0: "a"}, dict),
        (MyList([1, "a"]), MyList),
        (MyDict({0: "a"}), MyDict),
    )
    for obj, target in objs:
        assert validate(obj, target) is obj

    # nested
    obj = [[1, "a"], ["b"]]
    assert validate(obj, list[list]) is obj

    # bound of type parameter still applies
    class BoundList[T: int](list[T]):
        pass

    obj = BoundList([1, 2])
    assert validate(obj, BoundList) is obj
    with raises(ValidationError, match="No matching converters"):
        validate(BoundList([1, "a"]), BoundList)  # type: ignore

    # with conversion
    assert validate((1, "a"), list, LIST_VALIDATOR) == [1, "a"]
    result = validate((1, "a"), MyList, TypeValidator(tuple, MyList))
    assert type(result) is MyList
    assert result == [1, "a"]


def test_custom_iterable():
    """
    Test converting iterables which aren't builtin collections.
    """

    class CustomIterable:
        def __iter__(self) -> Iterator[str]:
            return iter(("1", "2"))

    def get_objs() -> tuple[Iterable[str], ...]:
        return (
            CustomIterable(),
            map(str, (1, 2)),
            {"1": None, "2": None}.keys(),
            deque(("1", "2")),
        )

    cases: tuple[tuple[Any, TypeValidator, Any], ...] = (
        (list[int], LIST_VALIDATOR, [1, 2]),
        (tuple[int, ...], TUPLE_VALIDATOR, (1, 2)),
        (tuple[int, int], TUPLE_VALIDATOR, (1, 2)),
        (set[int], SET_VALIDATOR, {1, 2}),
        (frozenset[int], FROZENSET_VALIDATOR, frozenset({1, 2})),
    )
    for target, validator, expected in cases:
        for obj in get_objs():
            assert validate(obj, target, validator, INT_VALIDATOR) == expected


def test_str_to_collection():
    """
    Test that strings aren't split into a collection, even though they're iterable.
    """
    for obj in ("ab", b"ab", bytearray(b"ab")):
        with raises(ValidationError, match="Can't convert items of"):
            validate(obj, list, LIST_VALIDATOR)


def test_custom_mapping():
    """
    Test converting mappings which aren't a `dict`.
    """

    class CustomMapping(Mapping[str, str]):
        def __getitem__(self, key: str) -> str:
            return {"a": "1"}[key]

        def __iter__(self) -> Iterator[str]:
            return iter(("a",))

        def __len__(self) -> int:
            return 1

    for obj in (CustomMapping(), MappingProxyType({"a": "1"}), ChainMap({"a": "1"})):
        result = validate(obj, dict[str, int], DICT_VALIDATOR, INT_VALIDATOR)
        assert result == {"a": 1}


def test_collection_converter():
    """
    Test converters which convert a whole collection to the same type of collection with
    different items.
    """
    cases: tuple[tuple[Any, Any, Any, Any], ...] = (
        ([1, 2], list[int], list[str], ["#1", "#2"]),
        ({1, 2}, set[int], set[str], {"#1", "#2"}),
        (frozenset({1}), frozenset[int], frozenset[str], frozenset({"#1"})),
        ((1, 2), tuple[int, ...], tuple[str, ...], ("#1", "#2")),
        ((1, 2), tuple[int, int], tuple[str, str], ("#1", "#2")),
    )

    def convert(obj: Any) -> Any:
        return type(obj)(f"#{o}" for o in obj)

    for obj, source, target, expected in cases:
        validator = TypeValidator(source, target, func=convert)

        # takes precedence over item validator, regardless of order
        assert validate(obj, target, validator) == expected
        assert validate(obj, target, validator, STR_VALIDATOR) == expected
        assert validate(obj, target, STR_VALIDATOR, validator) == expected

        # inline, nested, and in a union
        assert validate(obj, Annotated[target, validator]) == expected
        nested_target: Any = dict[int, list[target]]  # type: ignore
        assert validate({0: [obj]}, nested_target, validator) == {0: [expected]}
        assert validate(obj, target | None, validator) == expected
        assert validate(obj, int | (target | None), validator) == expected


def test_collection_converter_dict():
    """
    Test converter of a whole dict.
    """
    validator = TypeValidator(
        dict[str, int], dict[str, str], func=lambda obj: {k: f"#{obj[k]}" for k in obj}
    )
    assert validate({"a": 1}, dict[str, str], validator, STR_VALIDATOR) == {"a": "#1"}


def test_collection_converter_union():
    """
    Test selecting from a union of collections by what the converter supports.
    """
    validator = TypeValidator(
        list[int], list[str], func=lambda obj: [f"#{o}" for o in obj]
    )
    assert validate([1], list[bytes] | list[str], validator) == ["#1"]


def test_collection_converter_unused():
    """
    Test cases in which items are converted individually, or not at all, even though
    there's a converter for the collection.
    """

    def fail(obj: list[int]) -> list[str]:
        raise AssertionError("Shouldn't be used")

    validator = TypeValidator(list[int], list[str], func=fail)

    # already valid
    for obj in ([], ["a"]):
        assert validate(obj, list[str], validator) is obj

    # doesn't match source type or predicate
    assert validate([1, "a"], list[str], validator, STR_VALIDATOR) == ["1", "a"]
    validator = TypeValidator(
        list[int], list[str], func=fail, predicate_func=lambda obj: len(obj) > 1
    )
    assert validate([1], list[str], validator, STR_VALIDATOR) == ["1"]


def test_collection_converter_unspecified_items():
    """
    Test that converters which don't state their target's item types, and therefore may
    not convert the items, don't take precedence over item converters.
    """
    unspecified: tuple[tuple[Any, Any, Any], ...] = (
        ([1], list, list[str]),
        ([1], list[Any], list[str]),
        ([1], list[Any | str], list[str]),
        ([[1]], list[list], list[list[str]]),
    )
    for obj, converter_target, target in unspecified:
        validator = TypeValidator(list, converter_target, func=lambda obj: obj)
        result = validate(obj, target, STR_VALIDATOR, validator)
        assert result == ([["1"]] if isinstance(obj[0], list) else ["1"])

    # generic subclass: reaches item, which can't be constructed without a converter
    validator = TypeValidator(list, list[MyList], func=lambda obj: obj)
    with raises(ValidationError, match="Cannot construct instance of target type"):
        validate([MyList([1])], list[MyList[str]], STR_VALIDATOR, validator)

    # doesn't hide another converter which does state them
    general = TypeValidator(list, list, func=lambda obj: obj)
    specific = TypeValidator(
        list[int], list[str], func=lambda obj: [f"#{o}" for o in obj]
    )
    assert validate([1], list[str], specific, general) == ["#1"]


def test_collection_converter_error():
    """
    Test that an error in a collection converter is reported.
    """

    def fail(obj: list[int]) -> list[str]:
        raise ValueError("Invalid list")

    validator = TypeValidator(list[int], list[str], func=fail)
    with raises(ValidationError, match="Invalid list") as exc_info:
        validate([1], list[str], validator, STR_VALIDATOR)

    assert len(exc_info.value.errors) == 1


def test_cycle():
    """
    Test that an object containing itself raises an error.
    """
    obj: list[Any] = []
    obj.append(obj)

    with raises(ValidationError, match="Already processed object"):
        validate(obj, RecursiveType)


def test_invalid_converter():
    """
    Test validators which return an object of the wrong type.
    """
    return_str = TypeValidator(str, int, func=lambda obj: obj)
    with raises(ValidationError, match=r"failed: got a \(<class 'str'>\)"):
        validate("a", int, return_str)

    return_str_list = TypeValidator(str, list[int], func=lambda obj: [obj])
    with raises(ValidationError, match=r"failed: got \['a'\] \(<class 'list'>\)"):
        validate("a", list[int], return_str_list)


def test_validators_with_registry():
    """
    Test passing validators in addition to a registry.
    """
    registry = TypeValidatorRegistry(INT_VALIDATOR)
    result = validate(("1", "2"), list[int], LIST_VALIDATOR, registry=registry)
    assert result == [1, 2]

    # passed registry isn't modified
    assert registry.validators == (INT_VALIDATOR,)


def test_frozenset():
    """
    Test validating and converting to a frozen set.
    """
    obj = frozenset({1, 2})
    assert validate(obj, frozenset[int]) is obj
    assert validate([1, "2"], frozenset[int], FROZENSET_VALIDATOR, INT_VALIDATOR) == obj
