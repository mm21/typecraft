"""
Test end-to-end serialization via APIs.
"""

from typing import Annotated, Any, Literal

from pytest import raises

from typecraft.exceptions import SerializationError
from typecraft.serializing import TypeSerializer, TypeSerializerRegistry, serialize


def test_primitives():
    """
    Test serialization of primitives.
    """
    assert serialize(42) == 42
    assert serialize(42, source_type=int) == 42
    assert serialize(3.14, source_type=float) == 3.14
    assert serialize("hello", source_type=str) == "hello"
    assert serialize(True, source_type=bool) is True
    assert serialize(None, source_type=type(None)) is None
    assert serialize(None, source_type=None) is None


def test_builtin_collections():
    """
    Test serialization of builtin collections without custom serializers.
    """
    # list
    assert serialize([1, 2, 3]) == [1, 2, 3]
    assert serialize([1, 2, 3], source_type=list[int]) == [1, 2, 3]

    # tuple -> list (with Ellipsis)
    assert serialize((1, 2, 3)) == [1, 2, 3]
    assert serialize((1, 2, 3), source_type=tuple[int, ...]) == [1, 2, 3]

    # tuple -> list (fixed length)
    assert serialize((1, 2, 3), source_type=tuple[int, int, int]) == [1, 2, 3]
    assert serialize((1, "a"), source_type=tuple[int, str]) == [1, "a"]

    # set -> list (order may vary)
    result = serialize({1, 2, 3})
    assert isinstance(result, list)
    assert set(result) == {1, 2, 3}

    result = serialize({1, 2, 3}, source_type=set[int])
    assert isinstance(result, list)
    assert set(result) == {1, 2, 3}

    # frozenset -> list
    result = serialize(frozenset([1, 2, 3]))
    assert isinstance(result, list)
    assert set(result) == {1, 2, 3}

    # dict
    assert serialize({"a": 1, "b": 2}) == {"a": 1, "b": 2}
    assert serialize({"a": 1, "b": 2}, source_type=dict[str, int]) == {"a": 1, "b": 2}


def test_nested_collections():
    """
    Test serialization of nested collections.
    """
    # list[list[int]]
    obj: Any = [[1, 2], [3, 4]]
    assert serialize(obj) == [[1, 2], [3, 4]]
    assert serialize(obj, source_type=list[list[int]]) == [[1, 2], [3, 4]]

    # dict[str, list[int]]
    obj = {"a": [1, 2], "b": [3, 4]}
    assert serialize(obj) == {"a": [1, 2], "b": [3, 4]}
    assert serialize(obj, source_type=dict[str, list[int]]) == {
        "a": [1, 2],
        "b": [3, 4],
    }

    # list[tuple[int, str]]
    obj = [(1, "a"), (2, "b")]
    assert serialize(obj, source_type=list[tuple[int, str]]) == [[1, "a"], [2, "b"]]


def test_literal_values():
    """
    Test serialization of literal types (should pass through).
    """
    assert serialize("active", source_type=Literal["active", "inactive"]) == "active"
    assert serialize(42, source_type=Literal[42, 43, 44]) == 42


def test_empty_collections():
    """
    Test serialization of empty collections.
    """
    assert serialize([]) == []
    assert serialize([], source_type=list[int]) == []
    assert serialize({}) == {}
    assert serialize(set()) == []
    assert serialize(()) == []


def test_fixed_length_tuples():
    """
    Test serialization of fixed-length tuples with specific type for each element.
    """
    # homogeneous fixed-length tuple
    assert serialize((1, 2, 3)) == [1, 2, 3]

    # heterogeneous fixed-length tuple
    assert serialize((1, "a", 3.14)) == [1, "a", 3.14]
    assert serialize((42, "hello")) == [42, "hello"]

    # nested tuples
    assert serialize(((1, 2), (3, 4))) == [
        [1, 2],
        [3, 4],
    ]


def test_custom():
    """
    Test that custom objects can be serialized.
    """

    class CustomClass:
        value: int

        def __init__(self, value: int):
            self.value = value

    obj = CustomClass(42)
    serializer = TypeSerializer(CustomClass, int, func=lambda obj: obj.value)
    result = serialize(obj, serializer)
    assert result == 42


def test_nested_invalid():
    """
    Test collections containing an object which can't be serialized.
    """

    class NonSerializable:
        def __repr__(self) -> str:
            return type(self).__name__

    obj = NonSerializable()
    for collection in ((1, obj), {obj}):
        with raises(SerializationError) as exc_info:
            serialize(collection)

        assert len(exc_info.value.errors) == 1
        assert exc_info.value.errors[0].obj is obj


def test_set_not_comparable():
    """
    Test set containing an object which can't be sorted.
    """

    class NotComparable(int):
        __lt__ = None  # type: ignore

    with raises(SerializationError, match="Object '1' does not support comparison"):
        serialize({NotComparable(1)})

    assert serialize({NotComparable(1)}, sort_sets=False) == [1]


def test_source_type_mismatch():
    """
    Test object which doesn't match the length of the source type.
    """
    with raises(SerializationError, match="Tuple length mismatch: expected 1 from"):
        serialize((1, 2), source_type=tuple[int])


def test_registry():
    """
    Test registering a serializer.
    """
    serializer = TypeSerializer(complex, str, func=lambda obj: str(obj))
    registry = TypeSerializerRegistry()
    registry.register(serializer)

    assert registry.serializers == (serializer,)
    assert serialize([1j], registry=registry) == ["1j"]


def test_collection_converter():
    """
    Test serializers which convert a whole collection to the same type of collection.
    """
    serializer = TypeSerializer(
        list[complex], list[str], func=lambda obj: [f"#{o}" for o in obj]
    )
    item_serializer = TypeSerializer(complex, str, func=lambda obj: str(obj))

    assert serialize([1j], serializer, item_serializer) == ["#1j"]
    assert serialize({"a": [1j]}, serializer) == {"a": ["#1j"]}
    assert serialize([1j], serializer, source_type=list[complex]) == ["#1j"]

    # already serializable
    obj = [1]
    unused = TypeSerializer(list[int], list[str], func=lambda obj: ["unused"])
    assert serialize(obj, unused) is obj


def test_source_type_union():
    """
    Test selecting the member of a source type union for which the object is valid.
    """
    serializer = TypeSerializer(complex, str, func=lambda obj: f"#{obj}")
    source_type: Any = (
        list[Annotated[bytes, None]] | list[Annotated[complex, serializer]]
    )

    assert serialize([1j], source_type=source_type) == ["#1j"]
