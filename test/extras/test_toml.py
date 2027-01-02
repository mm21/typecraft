from __future__ import annotations

from pathlib import Path

import tomlkit
from pytest import mark, raises
from tomlkit.items import Array, InlineTable, Integer, String

from typecraft.extras.toml import (
    AoTWrapper,
    ArrayWrapper,
    BaseDocument,
    BaseInlineTable,
    BaseTable,
)
from typecraft.model.fields import Field


class DocumentTest(BaseDocument):
    string_test: String
    int_test: Integer
    optional_int_test: int | None = None
    optional_int_test_2: int | None = Field(default=None, alias="optional-int-test-2")
    optional_int_test_3: int | None = None
    inline_table_test: InlineTableTest
    optional_inline_table_test: InlineTableTest | None = None

    array_test: ArrayWrapper[int]
    nested_array_test: ArrayWrapper[ArrayWrapper[int]]
    inline_table_array_test: ArrayWrapper[InlineTableTest]

    table_test: TableTest = Field(alias="table-test")
    table_array_test: AoTWrapper[TableTest]


class TableTest(BaseTable):
    table_string_test: String


class InlineTableTest(BaseInlineTable):
    inline_table_string_test: str
    inline_table_int_test: int


DOCUMENT_STR = """\
string_test = "test string"
int_test = 123
optional_int_test = 456
optional-int-test-2 = 789
inline_table_test = {inline_table_string_test = "abc", inline_table_int_test = 123}
array_test = [1, 2, 3]
nested_array_test = [[1, 2, 3], [4, 5, 6], [7, 8, 9]]
inline_table_array_test = [
    {inline_table_string_test = "def", inline_table_int_test = 1},
    {inline_table_string_test = "ghi", inline_table_int_test = 2},
]

[table-test]
table_string_test = "table test string"

[[table_array_test]]
table_string_test = "table array test string 1"

[[table_array_test]]
table_string_test = "table array test string 2"
"""


def test_document():
    document = DocumentTest.loads(DOCUMENT_STR)

    assert document.string_test == "test string"

    assert document.int_test == 123

    assert document.optional_int_test == 456
    assert "optional_int_test" in document.tomlkit_obj
    document.optional_int_test = None
    assert "optional_int_test" not in document.tomlkit_obj

    document.optional_int_test = 457
    assert document.tomlkit_obj["optional_int_test"] == 457

    assert document.optional_int_test_2 == 789
    assert "optional-int-test-2" in document.tomlkit_obj
    document.optional_int_test_2 = None
    assert "optional-int-test-2" not in document.tomlkit_obj

    assert document.optional_int_test_3 is None

    assert document.inline_table_test.inline_table_string_test == "abc"
    assert document.inline_table_test.inline_table_int_test == 123

    assert document.optional_inline_table_test is None

    assert document.array_test == [1, 2, 3]

    assert document.nested_array_test == [[1, 2, 3], [4, 5, 6], [7, 8, 9]]

    assert len(document.inline_table_array_test) == 2
    it1, it2 = document.inline_table_array_test
    assert it1.inline_table_string_test == "def"
    assert it1.inline_table_int_test == 1
    assert it2.inline_table_string_test == "ghi"
    assert it2.inline_table_int_test == 2

    assert document.table_test.table_string_test == "table test string"

    assert len(document.table_array_test) == 2
    for i, table in enumerate(document.table_array_test):
        assert isinstance(table, TableTest)
        assert table.table_string_test == f"table array test string {i + 1}"

    # modify and read back

    document.array_test[0] = 10
    assert isinstance(document.array_test[0], Integer)
    assert document.array_test == [10, 2, 3]

    # TODO: after implementing type checks: should raise ValidationError
    # document.array_test[0] = '10'

    new_inner_array = ArrayWrapper([10])
    assert isinstance(new_inner_array.tomlkit_obj, Array)

    # has already been converted to tomlkit obj
    assert isinstance(new_inner_array[0], Integer)
    new_inner_array.append(20)
    assert isinstance(new_inner_array[1], Integer)
    document.nested_array_test[0] = new_inner_array
    assert document.nested_array_test[0] == [10, 20]

    new_inline_table = InlineTableTest(
        inline_table_string_test="jkl", inline_table_int_test=3
    )
    assert isinstance(new_inline_table.inline_table_string_test, String)
    assert isinstance(new_inline_table.inline_table_int_test, Integer)
    document.inline_table_array_test.append(new_inline_table)
    assert len(document.inline_table_array_test) == 3
    inline_table_array_test = document.tomlkit_obj["inline_table_array_test"]
    assert isinstance(inline_table_array_test, Array)
    assert len(inline_table_array_test) == 3
    assert all(isinstance(i, InlineTable) for i in inline_table_array_test)

    document.table_test = TableTest(
        table_string_test=tomlkit.string("table test string 2")
    )
    assert document.table_test.table_string_test == "table test string 2"
    assert isinstance(document.table_test.table_string_test, String)
    assert (
        document.tomlkit_obj["table-test"]["table_string_test"] == "table test string 2"
    )
    assert (
        document.table_test.table_string_test
        is document.tomlkit_obj["table-test"]["table_string_test"]
    )


class OptionalDocumentTest(BaseDocument):
    int_test: int | None = None


class ArrayDocumentTest(BaseDocument):
    array_test: ArrayWrapper[int]


def test_empty_document():
    """
    Test documents without any items, newly created and loaded.
    """
    assert OptionalDocumentTest().dumps() == ""

    document = OptionalDocumentTest.loads("")
    assert document.dumps() == ""

    document.int_test = 1
    assert document.dumps() == "int_test = 1\n"


def test_empty_array():
    """
    Test that changes to empty arrays are propagated.
    """
    assert ArrayWrapper().tomlkit_obj == []

    document = ArrayDocumentTest.loads("array_test = []\n")
    document.array_test.append(1)
    assert document.dumps() == "array_test = [1]\n"

    # remove last item and add another
    del document.array_test[0]
    assert document.dumps() == "array_test = []\n"
    document.array_test.append(2)
    assert document.dumps() == "array_test = [2]\n"


class AoTDocumentTest(BaseDocument):
    table_array_test: AoTWrapper[TableTest]


def test_load_dump(tmp_path: Path):
    """
    Test loading from and dumping to a file.
    """
    path = tmp_path / "test.toml"
    path.write_text("array_test = [1, 2]  # comment\n")

    document = ArrayDocumentTest.load(path)
    assert document.array_test == [1, 2]
    document.array_test[1] = 3
    document.dump(path)
    assert path.read_text() == "array_test = [1, 3]  # comment\n"


def test_array_slice():
    """
    Test assigning and deleting slices.
    """
    array = ArrayWrapper([1, 2, 3])
    array[:2] = [4]
    assert array == [4, 3]
    assert array.tomlkit_obj == [4, 3]
    assert repr(array) == "ArrayWrapper([4, 3])"

    del array[:1]
    assert array == [3]
    assert array.tomlkit_obj == [3]


def test_table_array():
    """
    Test newly created array of tables, including assigning a slice.
    """
    tables = [TableTest(table_string_test=tomlkit.string(s)) for s in "abc"]
    document = AoTDocumentTest(table_array_test=AoTWrapper(tables[:2]))

    def load_dumped() -> list[str]:
        loaded = AoTDocumentTest.loads(document.dumps())
        return [t.table_string_test for t in loaded.table_array_test]

    assert load_dumped() == ["a", "b"]

    document.table_array_test[1:] = [tables[2]]
    assert load_dumped() == ["a", "c"]


@mark.parametrize(
    "index",
    (
        slice(None),
        slice(1),
        slice(1, 3),
        slice(1, 1),
        slice(2, 1),
        slice(-2, None),
        slice(10, 20),
        slice(None, None, 2),
        slice(None, None, -1),
    ),
)
@mark.parametrize("values", ([], [7], [7, 8], [7, 8, 9, 10]))
@mark.parametrize(
    "string", ("[]", "[1, 2, 3, 4]", "[\n    1,\n    2, # two\n    3,\n]")
)
def test_loaded_array_slice(string: str, index: slice, values: list[int]):
    """
    Test that assigning a slice to a loaded array has the same result as for a list,
    including if the number of items doesn't match an extended slice.
    """
    document = ArrayDocumentTest.loads(f"array_test = {string}\n")
    original = document.dumps()
    expected = [int(i) for i in document.array_test]

    try:
        expected[index] = values
    except ValueError:
        with raises(ValueError, match="attempt to assign sequence"):
            document.array_test[index] = values
        assert document.dumps() == original
    else:
        document.array_test[index] = values

    assert document.array_test == expected
    assert document.tomlkit_obj["array_test"] == expected
    assert ArrayDocumentTest.loads(document.dumps()).array_test == expected


def test_loaded_array_slice_formatting():
    """
    Test that formatting is preserved upon replacing some items.
    """
    document = ArrayDocumentTest.loads(
        "array_test = [\n    1, # one\n    2, # two\n    3, # three\n]\n"
    )
    document.array_test[1:] = [20, 30]
    assert (
        document.dumps()
        == "array_test = [\n    1, # one\n    20, # two\n    30, # three\n]\n"
    )


def test_array_slice_invalid():
    """
    Test that neither the wrapper nor document is changed if an item is invalid.
    """
    document = AoTDocumentTest.loads('[[table_array_test]]\ntable_string_test = "a"\n')
    original = document.dumps()
    table = TableTest(table_string_test=tomlkit.string("b"))

    for values in ([table, 1], [table, object()]):
        with raises(ValueError):
            document.table_array_test[:] = values  # type: ignore

        assert len(document.table_array_test) == 1
        assert document.dumps() == original
