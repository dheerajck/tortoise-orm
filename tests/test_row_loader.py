"""Model instances built from DB rows must match what ``Model._init_from_db`` builds."""

from datetime import datetime, timezone
from decimal import Decimal

import pytest

from tests.testmodels import (
    Author,
    Book,
    Currency,
    DatetimeFields,
    DecimalFields,
    DoubleFK,
    EnumFields,
    JSONFields,
    Service,
    SourceFields,
    UUIDFields,
)
from tortoise.functions import Upper


async def _create_rows():
    await EnumFields.create(service=Service.python_programming, currency=Currency.EUR)
    await DatetimeFields.create(datetime=datetime(2026, 1, 2, 3, 4, 5, 6, tzinfo=timezone.utc))
    await DecimalFields.create(decimal=Decimal("1.2300"), decimal_nodec=18)
    await JSONFields.create(data={"a": [1, None]})
    await UUIDFields.create(data="12345678-1234-5678-1234-567812345678")
    await SourceFields.create(chars="a")


@pytest.mark.parametrize(
    "model", [EnumFields, DatetimeFields, DecimalFields, JSONFields, UUIDFields, SourceFields]
)
@pytest.mark.asyncio
async def test_same_as_init_from_db(db, model):
    await _create_rows()
    assert model._meta.get_row_loader() is not None
    instance = await model.all().first()

    table = model._meta.db_table
    _, rows = await model._meta.db.execute_query(f"SELECT * FROM {table}")  # nosec
    expected = model._init_from_db(**rows[0])

    assert vars(instance) == vars(expected)
    assert {k: type(v) for k, v in vars(instance).items()} == {
        k: type(v) for k, v in vars(expected).items()
    }


@pytest.mark.asyncio
async def test_loaded_instance_can_be_saved(db):
    await SourceFields.create(chars="a")
    instance = await SourceFields.get(chars="a")
    instance.chars = "b"
    await instance.save()
    assert await SourceFields.filter(chars="b").count() == 1


@pytest.mark.asyncio
async def test_custom_init_from_db_is_used(db, monkeypatch):
    await Author.create(name="a")

    def _init_from_db(cls, **kwargs):
        instance = super(Author, cls)._init_from_db(**kwargs)
        instance.loaded_name = kwargs["name"]
        return instance

    monkeypatch.setattr(Author, "_init_from_db", classmethod(_init_from_db), raising=False)
    monkeypatch.setattr(Author._meta, "_row_loaders", {})
    assert Author._meta.get_row_loader() is None
    assert (await Author.get(name="a")).loaded_name == "a"


@pytest.mark.asyncio
async def test_data_descriptor_is_used(db, monkeypatch):
    await Author.create(name="a")

    def set_name(self, value):
        self.__dict__["name"] = value.upper()

    descriptor = property(lambda self: self.__dict__["name"], set_name)
    monkeypatch.setattr(Author, "name", descriptor, raising=False)
    assert (await Author.all().first()).name == "A"


@pytest.mark.asyncio
async def test_select_related_same_table_twice_and_null(db):
    left = await DoubleFK.create(name="left")
    right = await DoubleFK.create(name="right", left=left)
    await DoubleFK.create(name="both", left=left, right=right)

    both = await DoubleFK.get(name="both").select_related("left", "right__left", "right__right")
    assert (both.left.name, both.right.name, both.right.left.name) == ("left", "right", "left")
    assert both.right.right is None

    without = await DoubleFK.get(name="left").select_related("left__left")
    assert without.left is None


@pytest.mark.asyncio
async def test_select_related_with_annotation(db):
    author = await Author.create(name="a")
    await Book.create(name="b", author=author, rating=1.5)
    book = await Book.annotate(upper=Upper("name")).select_related("author").get(name="b")
    assert (book.name, book.author.name, book.upper) == ("b", "a", "B")
