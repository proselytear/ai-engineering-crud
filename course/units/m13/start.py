"""В папке ai-engineering-crud скопируйте этот файл в course/.work/m13/gate.py для опыта с --student."""


def allow(row, actor, session):
    # row: actor, session, rev, reason, body. Проверяйте все условия явно.
    # actor и session справа от row получены в начале соединения.
    return False
