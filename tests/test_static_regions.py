from realbooks_cost_model.regions.static_regions import assign_static_region


def test_assign_zip_region():
    assert assign_static_region("FL", zip_code="34205") == "FL_ZIP_34205"


def test_assign_county_region():
    assert assign_static_region("FL", county="Manatee") == "FL_COUNTY_manatee"


def test_assign_metro_region():
    assert (
        assign_static_region("FL", metro_area="Tampa St Petersburg Clearwater")
        == "FL_MSA_tampa_st_petersburg_clearwater"
    )


def test_assign_state_region():
    assert assign_static_region("FL") == "FL_STATE"
