// C interface of the PlainOpenPDF tablet core, written by hand to match
// ffi_c/src/lib.rs. Change both together.
//
// Functions that can fail return 0 for success or one of the POP_ERROR_
// numbers. A PopBuffer the core hands out is freed with pop_buffer_free.
#ifndef PLAIN_OPEN_PDF_CORE_H
#define PLAIN_OPEN_PDF_CORE_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define POP_ERROR_UNKNOWN_DOCUMENT 1
#define POP_ERROR_INVALID_DOCUMENT 2
#define POP_ERROR_PASSWORD_REQUIRED 3
#define POP_ERROR_WRONG_PASSWORD 4
#define POP_ERROR_PAGE_OUT_OF_RANGE 5
#define POP_ERROR_PAGE_FAILED 6
#define POP_ERROR_INTERNAL 7
#define POP_ERROR_FILE_UNREADABLE 8
#define POP_ERROR_SAVE_FAILED 9
#define POP_ERROR_NO_EDITABLE_TEXT 10

// Bytes owned by the core and lent to the caller until pop_buffer_free.
// data is null when the buffer is empty.
typedef struct PopBuffer {
    uint8_t *data;
    size_t length;
} PopBuffer;

// The core's version, such as "0.1.0". Do not free it.
const char *pop_core_version(void);

// The licence notices of everything built into the library, as plain text.
// Do not free it.
const char *pop_core_notices(void);

// 1 when the PDF and OCR engines work in this build, otherwise 0.
int32_t pop_core_self_check(void);

// Free a buffer the core handed out, once.
void pop_buffer_free(PopBuffer buffer);

// Open the PDF in the bytes at data, which are copied. password is UTF-8,
// or null for none. On success *out_document names the document.
int32_t pop_document_open(const uint8_t *data, size_t length, const char *password,
                          uint64_t *out_document);

// Open the PDF in the file at path, which is UTF-8. The core reads the file
// itself, so the app never holds its bytes.
int32_t pop_document_open_file(const char *path, const char *password, uint64_t *out_document);

// Forget a document.
void pop_document_close(uint64_t document);

// The size of every page as displayed, in points: two doubles a page, width
// then height.
int32_t pop_document_page_sizes(uint64_t document, PopBuffer *out_sizes);

// Draw a page at scale pixels for each point, or smaller when the image
// would be too large. The pixels are red, green, blue, alpha bytes, row by
// row from the top left.
int32_t pop_document_render_page(uint64_t document, uint32_t page, double scale,
                                 uint32_t *out_width, uint32_t *out_height,
                                 PopBuffer *out_pixels);

// Read the text on a page's image with the built-in OCR model, as UTF-8
// without a zero byte at the end.
int32_t pop_document_recognize_page(uint64_t document, uint32_t page, PopBuffer *out_text);

// The results below are UTF-8 text, one item a line with tabs between its
// fields. Positions are in points from the top left of the displayed page.
// A missing number is "-".

// Bookmarks: level from 1, page from 0, distance down that page, title.
int32_t pop_document_outline(uint64_t document, PopBuffer *out_text);

// Links on a page: left, top, right, bottom, kind ("page", "uri" or
// "other"), page, distance down that page, address.
int32_t pop_document_links(uint64_t document, uint32_t page, PopBuffer *out_text);

// Words on a page: left, top, right, bottom, block, line, text.
int32_t pop_document_words(uint64_t document, uint32_t page, PopBuffer *out_text);

// Where needle is found on a page, ignoring case: the place's number from
// 0, then left, top, right, bottom; one line for each line it touches.
int32_t pop_document_search(uint64_t document, uint32_t page, const char *needle,
                            PopBuffer *out_text);

// A selection's areas are area_count rectangles of four numbers each: left,
// top, right, bottom, in points from the displayed page's top left.

// The text of the run of text the selected areas cover most, to show where
// the user types its replacement. POP_ERROR_NO_EDITABLE_TEXT when they cover
// no text the page shows.
int32_t pop_document_selected_text_run(uint64_t document, uint32_t page, const double *areas,
                                       uint32_t area_count, PopBuffer *out_text);

// Replace the run of text the selected areas cover most with text; empty or
// null text removes it. It stays on one line and is made smaller when longer.
// The file changes only when it is saved.
int32_t pop_document_replace_text(uint64_t document, uint32_t page, const double *areas,
                                  uint32_t area_count, const char *text);

// The notes kept inside the document, as UTF-8 text; empty when it has none.
int32_t pop_document_notes(uint64_t document, PopBuffer *out_text);

// Put text in the document as its notes. Empty or null text removes them.
// The file changes only when the document is saved.
int32_t pop_document_set_notes(uint64_t document, const char *text);

// Write the document, with its changes, to a new file at path and check that
// it opens again. *out_left_out is how many damaged parts were left out.
int32_t pop_document_save_file(uint64_t document, const char *path, uint32_t *out_left_out);

// Write a copy of the document to a new file at path with its pages joined
// into one tall page, and check that it opens. With trim_blank_space not 0,
// blank space above and below each page, and blank pages, are left out. The
// open document keeps its pages. out_counts receives three numbers: the
// copy's pages, the pages placed, and the blank pages left out.
int32_t pop_document_save_continuous_file(uint64_t document, const char *path,
                                          int32_t trim_blank_space, uint32_t *out_counts);

// Write a copy of the document for printing to a file at path: as it is now
// and without password protection. Delete the copy when printing is done.
int32_t pop_document_print_file(uint64_t document, const char *path);

// Tell the core the folder where it keeps what it reads from page images:
// the app's cache folder.
void pop_core_set_cache_folder(const char *folder);

// Read a page's image with the OCR model and keep its words, so that the
// words and search results of the page include them.
int32_t pop_document_recognize_words(uint64_t document, uint32_t page, uint32_t *out_words);

// 1 when reading the page's image would add text: the page has none of its
// own and has not been read. Otherwise 0.
int32_t pop_document_needs_recognition(uint64_t document, uint32_t page);

#ifdef __cplusplus
}
#endif

#endif
