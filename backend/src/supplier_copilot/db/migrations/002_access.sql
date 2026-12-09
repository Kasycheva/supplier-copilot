-- 002: права ролей. Ролі sc_app, sc_agent, sc_limits створює скрипт (python -m supplier_copilot.db roles)
-- до застосування міграцій, бо паролі не можна зберігати у файлах репозиторію.
--
-- Принцип: кожній ролі — мінімум прав, потрібних для її роботи.

-- Ніхто «за замовчуванням» не може створювати об'єкти в public
REVOKE CREATE ON SCHEMA public FROM PUBLIC;

DO $$
BEGIN
    EXECUTE format('GRANT CONNECT ON DATABASE %I TO sc_app, sc_agent, sc_limits', current_database());
END
$$;

-- Застосунок: читання й запис даних у core
GRANT USAGE ON SCHEMA core TO sc_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA core TO sc_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA core TO sc_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA core GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO sc_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA core GRANT USAGE, SELECT ON SEQUENCES TO sc_app;
-- Застосунок показує користувачеві ті самі вітрини, що бачить агент
GRANT USAGE ON SCHEMA agent TO sc_app;
GRANT SELECT ON ALL TABLES IN SCHEMA agent TO sc_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA agent GRANT SELECT ON TABLES TO sc_app;

-- Агент: лише читання вітрин в agent; до core доступу немає зовсім
GRANT USAGE ON SCHEMA agent TO sc_agent;
GRANT SELECT ON ALL TABLES IN SCHEMA agent TO sc_agent;
ALTER DEFAULT PRIVILEGES IN SCHEMA agent GRANT SELECT ON TABLES TO sc_agent;
-- Обмеження на рівні ролі (працюють і через pooled-підключення для нових з'єднань)
ALTER ROLE sc_agent SET default_transaction_read_only = on;
ALTER ROLE sc_agent SET statement_timeout = '5s';
ALTER ROLE sc_agent SET idle_in_transaction_session_timeout = '10s';

-- Лічильники лімітів: лише своя таблиця
GRANT USAGE ON SCHEMA service TO sc_limits;
GRANT SELECT, INSERT, UPDATE, DELETE ON service.rate_limits TO sc_limits;
ALTER ROLE sc_limits SET statement_timeout = '2s';
