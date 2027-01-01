(validation-and-serialization)=
# Validation and serialization

The validation and serialization layers are two faces of the same conversion engine. Both walk an annotation, dispatching to type-based converters at each level.

- **Validation** moves loose data (e.g. JSON, kwargs) towards a typed Python representation.
- **Serialization** moves a typed Python representation back to JSON-compatible primitives (`str`, `int`, `float`, `bool`, `None`, `list`, `dict`).

## `validate()`

By default, `validate()` only accepts objects that already match the target annotation; it fails otherwise. To convert objects, pass validators or set `use_builtin_validators=True`, which enables builtin ones for target types that aren't JSON-serializable, like `date`, dataclasses, and models:

<!-- pyprojkit-example-start test="test/test_examples.py::test_validate" -->
```python
from datetime import date
from typing import Annotated

from typecraft import validate
from typecraft.validating import TypeValidator

# no conversions by default
print(validate([1, 2, 3], list[int]))

# builtin validators: convert to types which aren't JSON-serializable
print(validate(["2026-01-01"], list[date], use_builtin_validators=True))

# custom validators
str_to_int = TypeValidator(str, int)
print(validate(["1", "2", 3], list[int], str_to_int))

# arbitrarily nested generics are walked recursively
result = validate(
    [[("1", "2"), ("3", "4")], [("5", "6")]],
    list[list[list[int]]],
    str_to_int,
    TypeValidator(tuple, list),
)
print(result)

# Annotated[] is transparent
result = validate(
    ["1", "2", "3"],
    Annotated[list[int], "positive integers"],
    str_to_int,
)
print(result)
```

```text
[1, 2, 3]
[datetime.date(2026, 1, 1)]
[1, 2, 3]
[[[1, 2], [3, 4]], [[5, 6]]]
[1, 2, 3]
```
<!-- pyprojkit-example-end -->

When validation fails, all errors found in the object tree are aggregated into a single `ValidationError` with a path-aware message:

<!-- pyprojkit-example-start test="test/test_examples.py::test_validation_error" -->
```python
from typecraft import ValidationError, validate

try:
    validate([1, 2, "3"], list[str | float])
except ValidationError as e:
    print(e)
```

```text
2 validation errors for list[str | float]
[0]=1: int -> str | float: TypeError
  Errors during union member conversion:
    str: No matching converters
    float: No matching converters
[1]=2: int -> str | float: TypeError
  Errors during union member conversion:
    str: No matching converters
    float: No matching converters
```
<!-- pyprojkit-example-end -->

## `serialize()`

`serialize()` walks an object and produces a JSON-compatible value: `str`, `int`, `float`, `bool`, `None`, or a `list`/`dict` of the same. Builtin types like `tuple`, `set`, `date`, and `datetime` are converted automatically:

<!-- pyprojkit-example-start test="test/test_examples.py::test_serialize" -->
```python
import datetime

from typecraft import serialize

print(serialize((1, 2, 3)))
print(serialize({1, 2, 3}))
print(serialize({"a": [1, 2], "b": [3, 4]}))

# datetimes are serialized to ISO-8601 strings
print(serialize(datetime.date(2026, 1, 1)))
```

```text
[1, 2, 3]
[1, 2, 3]
{'a': [1, 2], 'b': [3, 4]}
2026-01-01
```
<!-- pyprojkit-example-end -->

By default, the source type is inferred from the object. Pass `source_type` to influence dispatch. For example, when a fixed-length `tuple[int, str]` should be matched by a converter declared on that exact type rather than the generic `tuple[Any, ...]`.

## Custom type-based converters

The conversion engine is driven by a registry of converters. A `TypeValidator` is a function (or callable) that converts an object of one type to another, paired with declarative match rules:

<!-- pyprojkit-example-start test="test/test_examples.py::test_type_validator" -->
```python
from typecraft import validate
from typecraft.validating import TypeValidator


class Celsius:
    degrees: float

    def __init__(self, degrees: float):
        self.degrees = degrees


# convert from float to Celsius
celsius_validator = TypeValidator(float, Celsius, func=lambda d: Celsius(d))

result = validate(20.0, Celsius, celsius_validator)
assert isinstance(result, Celsius)
print(result.degrees)
```

```text
20.0
```
<!-- pyprojkit-example-end -->

Converters work just as well on parameterized types:

<!-- pyprojkit-example-start test="test/test_examples.py::test_parameterized_validator" -->
```python
from typecraft import validate
from typecraft.validating import TypeValidator

# only convert lists of positive ints
positive_validator = TypeValidator(
    list[int],
    tuple[str, ...],
    func=lambda obj: tuple(str(o) for o in obj),
    predicate_func=lambda obj: all(o > 0 for o in obj),
)

print(validate([1, 2, 3], tuple[str, ...], positive_validator))
```

```text
('1', '2', '3')
```
<!-- pyprojkit-example-end -->

Validators can be passed individually to `validate()` or grouped into a `TypeValidatorRegistry` for reuse. The same applies symmetrically to `TypeSerializer` and `TypeSerializerRegistry`.

Converters can also be attached inline using `Annotated[]`:

<!-- pyprojkit-example-start test="test/test_examples.py::test_inline_converters" -->
```python
from typing import Annotated

from typecraft import serialize, validate
from typecraft.serializing import TypeSerializer
from typecraft.validating import TypeValidator


class MyClass:
    val: int

    def __init__(self, val: int):
        self.val = val


MY_CLASS_VALIDATOR = TypeValidator(int, MyClass, func=lambda obj: MyClass(obj))
MY_CLASS_SERIALIZER = TypeSerializer(MyClass, int, func=lambda obj: obj.val)

type MyClassType = Annotated[MyClass, MY_CLASS_VALIDATOR, MY_CLASS_SERIALIZER]

# validation discovers the inline validator
validated = validate([0, 1, 2], list[MyClassType])
assert all(isinstance(o, MyClass) for o in validated)

# serialization discovers the inline serializer
print(serialize(validated, source_type=list[MyClassType]))
```

```text
[0, 1, 2]
```
<!-- pyprojkit-example-end -->

## Plain and predicate validators

Two lighter-weight validator forms run at the annotation level itself, without matching based on type:

- `PredicateValidator` accepts the object if a boolean function returns `True`, and raises otherwise.
- `PlainValidator` runs an arbitrary function; its return value replaces the object, and exceptions become validation errors.

<!-- pyprojkit-example-start test="test/test_examples.py::test_plain_validators" -->
```python
from typing import Annotated

from typecraft import validate
from typecraft.validating import PlainValidator, PredicateValidator

# predicate
positive = PredicateValidator(lambda x: x > 0)
print(validate([1, 2, 3], list[Annotated[int, positive]]))


# transformer (mode="before" runs prior to type-based validation)
def strip(val: object) -> object:
    return val.strip() if isinstance(val, str) else val


stripped = PlainValidator(strip, mode="before")
print(validate(["  a  ", " b", "c "], list[Annotated[str, stripped]]))
```

```text
[1, 2, 3]
['a', 'b', 'c']
```
<!-- pyprojkit-example-end -->

## Validator library

For common validation tasks, `typecraft.lib` provides ready-made `BaseValidator` subclasses:

<!-- pyprojkit-example-start test="test/test_examples.py::test_validator_library" -->
```python
from typing import Annotated

from typecraft import validate
from typecraft.lib import EmailValidator, IntValidator, StrValidator

# numeric bounds
type PortType = Annotated[int, IntValidator(gt=0, lt=65536)]
print(validate(8080, PortType))

# string length bounds
type ShortStrType = Annotated[str, StrValidator(min_len=1, max_len=64)]
print(validate("hello", ShortStrType))

# email pattern
type EmailType = Annotated[str, EmailValidator()]
print(validate("user@example.com", EmailType))
```

```text
8080
hello
user@example.com
```
<!-- pyprojkit-example-end -->

Build your own by subclassing `BaseValidator[T]` and implementing `validate()`.

## Symmetric converters

When validation and serialization are symmetric, `BaseSymmetricTypeConverter` lets you express both in a single class:

<!-- pyprojkit-example-start test="test/test_examples.py::test_symmetric_converter" part="converter" show="code" -->
```python
from typecraft.converting.converter.symmetric import BaseSymmetricTypeConverter
from typecraft.serializing import SerializationFrame
from typecraft.validating import ValidationFrame


class RangeConverter(BaseSymmetricTypeConverter[list[int], range]):
    """
    `range` <-> `[start, stop, step]` list.
    """

    @classmethod
    def can_validate(cls, obj: list[int]) -> bool:
        return 1 <= len(obj) <= 3

    @classmethod
    def validate(cls, obj: list[int], frame: ValidationFrame) -> range:
        return range(*obj)

    @classmethod
    def serialize(cls, obj: range, frame: SerializationFrame) -> list[int]:
        return [obj.start, obj.stop, obj.step]


# extract the validator/serializer
validator = RangeConverter.as_validator()
serializer = RangeConverter.as_serializer()
```
<!-- pyprojkit-example-end -->

Type parameters serve as the source/target types for the validator and serializer, so you don't have to repeat them.

## `Adapter`: bidirectional convenience

For ad-hoc validation and serialization of a specific type, `Adapter` packages both directions and an optional pair of registries into a single object:

<!-- pyprojkit-example-start test="test/test_examples.py::test_symmetric_converter" part="adapter" -->
```python
from typecraft.adapter import Adapter
from typecraft.serializing import TypeSerializerRegistry
from typecraft.validating import TypeValidatorRegistry

adapter = Adapter(
    range,
    validator_registry=TypeValidatorRegistry(RangeConverter.as_validator()),
    serializer_registry=TypeSerializerRegistry(RangeConverter.as_serializer()),
)

print(adapter.validate([0, 10]))
print(adapter.serialize(range(10)))
```

```text
range(0, 10)
[0, 10, 1]
```
<!-- pyprojkit-example-end -->
