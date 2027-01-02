(toml-extra)=
# TOML extra

The `typecraft.extras.toml` module layers TypeCraft's modeling on top of [`tomlkit`](https://github.com/python-poetry/tomlkit) to provide a typed, mutable, round-trippable interface for TOML documents. Field assignments are propagated to the underlying `tomlkit` tree, so item-level details like array multiline-ness, comments, and key ordering are preserved when the document is dumped.

## Documents and tables

Subclass `BaseDocument` for the top-level document and `BaseTable` / `BaseInlineTable` for nested tables. Field types may be Python primitives, `tomlkit` item types, or other wrapper subclasses:

<!-- pyprojkit-example-start test="test/test_examples.py::test_toml_document" part="define" show="code" -->
```python
from tomlkit.items import Integer, String

from typecraft import Field
from typecraft.extras.toml import BaseDocument, BaseInlineTable, BaseTable


class ServerTable(BaseTable):
    host: String
    port: Integer


class CredentialsInline(BaseInlineTable):
    user: str
    password: str


class Config(BaseDocument):
    name: String
    server: ServerTable = Field(alias="server")
    credentials: CredentialsInline
    optional_note: str | None = None
```
<!-- pyprojkit-example-end -->

## Arrays

Use `ArrayWrapper[T]` for arrays of primitive or inline-table items, and `AoTWrapper[T]` for arrays of standalone tables:

<!-- pyprojkit-example-start test="test/test_examples.py::test_toml_arrays" show="code" -->
```python
from tomlkit.items import String

from typecraft.extras.toml import AoTWrapper, ArrayWrapper, BaseDocument, BaseTable


class Endpoint(BaseTable):
    path: String
    method: String


class API(BaseDocument):
    allowed_ports: ArrayWrapper[int]
    grid: ArrayWrapper[ArrayWrapper[int]]
    endpoints: AoTWrapper[Endpoint]
```
<!-- pyprojkit-example-end -->

The wrappers behave like ordinary `MutableSequence`s &mdash; iterate, index, append, slice-assign, and so on. Mutations propagate to the underlying `tomlkit` array.

## Round-tripping

Loading parses with `tomlkit` and validates the result against your model. Dumping emits the wrapped `tomlkit` document, so any formatting that came in is preserved on the way out:

<!-- pyprojkit-example-start test="test/test_examples.py::test_toml_document" part="round-trip" -->
```python
from pathlib import Path

config = Config.loads("""\
name = "my-service"
credentials = {user = "admin", password = "hunter2"}

[server]
host = "0.0.0.0"
port = 8080
""")

assert config.server.port == 8080

# mutate freely; the underlying tomlkit document tracks changes
config.server.port = 9090
config.optional_note = "patched"

# dump preserves the original structure plus our edits
print(config.dumps())

# or write straight to a file
config.dump(Path("config.toml"))
```

```text
name = "my-service"
credentials = {user = "admin", password = "hunter2"}
optional_note = "patched"

[server]
host = "0.0.0.0"
port = 9090
```
<!-- pyprojkit-example-end -->

Setting an `Optional` field to `None` removes the corresponding key from the document, and assigning a wrapper instance plugs it into the same `tomlkit` tree:

<!-- pyprojkit-example-start test="test/test_examples.py::test_toml_document" part="assign" show="code" -->
```python
new_server = ServerTable(host="127.0.0.1", port=8000)
config.server = new_server

# the new table is now part of the same document
assert config.tomlkit_obj["server"]["port"] == 8000

config.optional_note = None
assert "optional_note" not in config.tomlkit_obj
```
<!-- pyprojkit-example-end -->
