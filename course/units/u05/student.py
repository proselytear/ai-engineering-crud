"""Допуск уведомления. Проверка из workspace: docker compose run --rm study demo u05 --student"""


def admit(current, event):
    """Верните True или False, не изменяя словари.

    В обоих словарях строки task, assignment, operation, spec_rev, snapshot.
    В current также есть флаг waiting и целые now, until.
    Сверьте адресата, основание проверки и открытое окно ожидания [0, until).
    """
    raise NotImplementedError("Допишите admit в units/u05/student.py")
