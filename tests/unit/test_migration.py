from io import StringIO

from alembic import command
from alembic.config import Config


def test_offline_migration_targets_mariadb_and_is_reversible():
    output = StringIO()
    config = Config("alembic.ini", output_buffer=output)
    command.upgrade(config, "head", sql=True)
    ddl = output.getvalue()
    assert "CREATE TABLE products" in ddl
    assert "ENGINE=InnoDB" in ddl
    assert "CHARSET=utf8mb4" in ddl
    assert "COLLATE utf8mb4_unicode_ci" in ddl
    assert "AUTO_INCREMENT" in ddl
    assert "DATETIME(6)" in ddl
    assert "uq_products_sku" in ddl
    output = StringIO()
    config.output_buffer = output
    command.downgrade(config, "0001:base", sql=True)
    assert "DROP TABLE products" in output.getvalue()
