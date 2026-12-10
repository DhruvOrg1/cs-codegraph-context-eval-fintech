from neobank.utils.pagination import offset_for_page, paginate


def test_offset_for_first_page_is_zero():
    assert offset_for_page(0, 20) == 0


def test_offset_for_second_page():
    assert offset_for_page(1, 20) == 20


def test_offset_for_third_page():
    assert offset_for_page(2, 20) == 40


def test_total_pages_rounds_up():
    page = paginate(items=[], page=0, page_size=10, total_items=25)
    assert page.total_pages() == 3


def test_total_pages_zero_page_size():
    page = paginate(items=[], page=0, page_size=0, total_items=25)
    assert page.total_pages() == 0


def test_has_next_true_when_more_items_remain():
    page = paginate(items=[], page=0, page_size=10, total_items=25)
    assert page.has_next() is True


def test_has_next_false_on_last_page():
    page = paginate(items=[], page=2, page_size=10, total_items=25)
    assert page.has_next() is False
