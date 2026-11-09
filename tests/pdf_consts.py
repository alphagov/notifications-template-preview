# The source pdfs are located here - https://github.com/alphagov/notifications-utils/tree/master/tests/testfiles
# If you wish to add a new source file then you will also need to add it to the .gitignore file


def file(filename):
    with open(filename, "rb") as f:
        return f.read()


# valid
valid_letter = file("tests/test_pdfs/valid_letter.pdf")
blank_with_address = file("tests/test_pdfs/blank_with_address.pdf")
already_has_notify_tag = file("tests/test_pdfs/already_has_notify_tag.pdf")
address_with_unusual_coordinates = file("tests/test_pdfs/address_with_unusual_coordinates.pdf")
address_with_multiple_unusual_coordinates = file("tests/test_pdfs/address_with_multiple_unusual_coordinates.pdf")
address_with_large_space_in_a_line = file("tests/test_pdfs/address_with_large_space_in_a_line.pdf")
content_up_to_boundary_edges = file("tests/test_pdfs/content_up_to_boundary_edges.pdf")

# invalid address, due to line order getting mixed up when address is extracted
address_where_paragraphs_do_not_match_visual_order = file(
    "tests/test_pdfs/address_where_paragraphs_do_not_match_visual_order.pdf"
)

# unable-to-read-file
not_pdf = file("tests/test_pdfs/invalid-svg-file.svg")

# this is also not a pdf
hm_government_svg = file("tests/test_pdfs/hm-government.svg")

# no metadata for logging
pdf_with_no_metadata = file("tests/test_pdfs/pdf_with_no_metadata.pdf")

# letter-not-a4-portrait-oriented
a3_size = file("tests/test_pdfs/a3_size.pdf")
a5_size = file("tests/test_pdfs/a5_size.pdf")
# page is orientated in landscape
landscape_oriented_page = file("tests/test_pdfs/landscape_oriented_page.pdf")
# page is orientated portrait but rotated 90º
landscape_rotated_page = file("tests/test_pdfs/landscape_rotated_page.pdf")

# content-outside-printable-area
address_block_repeated_on_second_page = file("tests/test_pdfs/address_block_repeated_on_second_page.pdf")
address_margin = file("tests/test_pdfs/address_margin.pdf")
example_dwp_pdf = file("tests/test_pdfs/example_dwp_pdf.pdf")
no_colour = file("tests/test_pdfs/no_colour.pdf")
repeated_address_block = file("tests/test_pdfs/repeated_address_block.pdf")

# notify-tag-found-in-content
notify_tag_on_first_page = file("tests/test_pdfs/notify_tag_on_first_page.pdf")
notify_tags_on_page_2_and_4 = file("tests/test_pdfs/notify_tags_on_page_2_and_4.pdf")

# invalid first two lines of the address
invalid_address_line_1 = file("tests/test_pdfs/invalid_address_line_1.pdf")
invalid_address_line_2 = file("tests/test_pdfs/invalid_address_line_2.pdf")

# address-is-empty
multi_page_pdf = file("tests/test_pdfs/multi_page_pdf.pdf")  # (10 pages long)
blank_page = file("tests/test_pdfs/blank_page.pdf")
# bad postcode
bad_postcode = file("tests/test_pdfs/bad_postcode.pdf")
# non-UK address
non_uk_address = file("tests/test_pdfs/non_uk_address.pdf")
# wrong number of address lines
blank_with_2_line_address = file("tests/test_pdfs/blank_with_2_line_address.pdf")
blank_with_8_line_address = file("tests/test_pdfs/blank_with_8_line_address.pdf")
# page is orientated landscape but rotated 90º - all the text is sideways but it's still portrait. OK
portrait_rotated_page = file("tests/test_pdfs/portrait_rotated_page.pdf")
# invalid char in address
invalid_address_character = file("tests/test_pdfs/invalid_address_character.pdf")
# no fixed abode in the address
no_fixed_abode = file("tests/test_pdfs/no_fixed_abode.pdf")
# BFPO address with a country (invalid)
international_bfpo = file("tests/test_pdfs/international_bfpo.pdf")

# we don't test validation for these files, just colour transformation
rgb_image_pdf = file("tests/test_pdfs/rgb_image.pdf")
cmyk_and_rgb_images_in_one_pdf = file("tests/test_pdfs/cmyk_and_rgb_in_one_pdf.pdf")
cmyk_image_pdf = file("tests/test_pdfs/cmyk_image.pdf")
rgb_black_pdf = file("tests/test_pdfs/rgb_black.pdf")

# sample where logo was being stripped
public_guardian_sample = file("tests/test_pdfs/public_guardian_sample.pdf")
# sample where address wasn't redacted
hackney_sample = file("tests/test_pdfs/hackney_sample.pdf")

# pdf with no 'resources' on the last page (also has content outside the printable area)
no_resources_on_last_page = file("tests/test_pdfs/no_resources_on_last_page.pdf")


# Notify tag encroachment
notify_encroachment_in_notify_tag_bounding_box = file(
    "tests/test_pdfs/notify_encroachment_in_notify_tag_bounding_box.pdf"
)

notify_tag_encroachment_outside_notify_tag_bbox = file(
    "tests/test_pdfs/notify_tag_encroachment_outside_notify_tag_bbox.pdf"
)
