-- 002: права ролей. Роли sc_app, sc_agent, sc_limits создаёт скрипт (python -m supplier_copilot.db roles)
-- до применения миграций, потому что пароли нельзя хранить в файлах репозитория.
--
-- Принцип: каждой роли — минимум прав, нужных для её работы.

-- Никто «по умолчанию» не может создавать объекты в public
REVOKE CREATE ON SCHEMA public FROM PUBLIC;

DO $$
BEGIN
    EXECUTE format('GRANT CONNECT ON DATABASE %I TO sc_app, sc_agent, sc_limits', current_database());
END
$$;

-- Приложение: чтение и запись данных в core
GRANT USAGE ON SCHEMA core TO sc_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA core TO sc_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA core TO sc_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA core GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO sc_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA core GRANT USAGE, SELECT ON SEQUENCES TO sc_app;
-- Приложение показывает пользователю те же витрины, что видит агент
GRANT USAGE ON SCHEMA agent TO sc_app;
GRANT SELECT ON ALL TABLES IN SCHEMA agent TO sc_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA agent GRANT SELECT ON TABLES TO sc_app;

-- Агент: только чтение витрин в agent; к core доступа нет совсем
GRANT USAGE ON SCHEMA agent TO sc_agent;
GRANT SELECT ON ALL TABLES IN SCHEMA agent TO sc_agent;
ALTER DEFAULT PRIVILEGES IN SCHEMA agent GRANT SELECT ON TABLES TO sc_agent;
-- Ограничения на уровне роли (работают и через pooled-подключение для новых соединений)
ALTER ROLE sc_agent SET default_transaction_read_only = on;
ALTER ROLE sc_agent SET statement_timeout = '5s';
ALTER ROLE sc_agent SET idle_in_transaction_session_timeout = '10s';

-- Счётчики лимитов: только своя таблица
GRANT USAGE ON SCHEMA service TO sc_limits;
GRANT SELECT, INSERT, UPDATE, DELETE ON service.rate_limits TO sc_limits;
ALTER ROLE sc_limits SET statement_timeout = '2s';
