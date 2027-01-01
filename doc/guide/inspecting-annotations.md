(inspecting-annotations)=
# Inspecting annotations

The `Annotation` class is the core typing primitive. It wraps any annotation (including aliases, generics, unions, `Literal[]`, `Annotated[]`, and callables) and exposes a uniform interface for inspecting and reasoning about it.

## The `Annotation` container

<!-- pyprojkit-example-start test="test/test_examples.py::test_annotation" -->
```python
from typing import Literal

from typecraft import Annotation

# basic types
a = Annotation(int)
print(a.raw, a.concrete_type)

# generic types
a = Annotation(list[int])
print(a.origin, a.concrete_type, a.arg_annotations[0].raw)

# unions
a = Annotation(int | str)
assert a.is_union
print([arg.raw for arg in a.arg_annotations])

# literals
a = Annotation(Literal["a", "b", "c"])
assert a.is_literal
print(a.args)

# type aliases are unwrapped
type IntList = list[int]
a = Annotation(IntList)
print(a.origin, a.arg_annotations[0].raw)
```

```text
<class 'int'> <class 'int'>
<class 'list'> <class 'list'> <class 'int'>
[<class 'int'>, <class 'str'>]
('a', 'b', 'c')
<class 'list'> <class 'int'>
```
<!-- pyprojkit-example-end -->

`Annotation` instances are cached by identity, which makes recursive type aliases safe to traverse:

<!-- pyprojkit-example-start test="test/test_examples.py::test_recursive_alias" show="code" -->
```python
type RecursiveAlias = list[RecursiveAlias] | int

a = Annotation(RecursiveAlias)
list_ann, int_ann = a.arg_annotations

# the inner list[RecursiveAlias] is the same Annotation object as `a`
assert list_ann.arg_annotations[0] is a
```
<!-- pyprojkit-example-end -->

## Instance and subtype checks

The two most common questions about an annotation are "does this object satisfy it?" (an `isinstance`-like check) and "is this annotation narrower than that one?" (an `issubclass`-like check). TypeCraft exposes both, with full awareness of generics, unions, and `Literal[]`:

<!-- pyprojkit-example-start test="test/test_examples.py::test_checks" show="code" -->
```python
from typing import Any, Literal

from typecraft import is_instance, is_narrower

# check if an object satisfies an annotation
assert is_instance(1, int | str)
assert is_instance([1, 2, "3"], list[int | str])
assert not is_instance([1, 2, "3"], list[int])
assert is_instance("a", Literal["a", "b", "c"])

# check if one annotation is narrower (more specific) than another
assert is_narrower(int, int | str)
assert is_narrower(list[int], list[int | str])
assert is_narrower(Literal["a"], Literal["a", "b"])

# Any is both the top type and the bottom type
assert is_narrower(int, Any)
assert is_narrower(Any, int)
```
<!-- pyprojkit-example-end -->

These functions accept either a raw annotation or an `Annotation` instance, so they're equally usable in throwaway checks and in code that already has an `Annotation` in hand.

## Working with `Annotated[]` metadata

`Annotation` automatically splits `Annotated[]` into the underlying type and its extras, exposing both:

<!-- pyprojkit-example-start test="test/test_examples.py::test_annotated_metadata" -->
```python
from dataclasses import dataclass
from typing import Annotated

from typecraft import Annotation


@dataclass
class Unit:
    name: str


a = Annotation(Annotated[float, Unit("meters"), "positive"])

# the wrapped type
print(a.raw, a.concrete_type)

# extras preserved as a tuple in declaration order
units = [e for e in a.extras if isinstance(e, Unit)]
print(units[0].name)
assert "positive" in a.extras
```

```text
<class 'float'> <class 'float'>
meters
```
<!-- pyprojkit-example-end -->

This is the same machinery that the validation and serialization layers use to discover converters declared inline as `Annotated[T, ...]` extras (see below).
