import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from paycore.db.base import Base
from paycore.models import entities  # noqa: F401

@pytest.fixture
def sqlite_session():
    engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as session:
        yield session
    Base.metadata.drop_all(engine)
    engine.dispose()
