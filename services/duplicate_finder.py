def find_duplicate_orders(orders):
    duplicates = []
    for first in orders:
        for second in orders:
            if first is not second and first["id"] == second["id"]:
                if first not in duplicates:
                    duplicates.append(first)
    return duplicates
