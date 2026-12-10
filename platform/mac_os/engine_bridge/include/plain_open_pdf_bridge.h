// C interface of the PlainOpenPDF macOS engine bridge, written by hand to
// match engine_bridge/src/lib.rs. Change both together.
//
// Conventions, the same for every function:
// - A document is a number from a table. Calls on one document run one at a
//   time; calls on different documents may run side by side.
// - A function returns POP_OK or a failure status. On a failure, `error`
//   (when not NULL) receives a message as UTF-8 text.
// - Structured results are JSON text in a PopBuffer; pixels and file bytes
//   are raw bytes in one. Free every buffer with pop_buffer_free.
// - Text arguments are null-terminated UTF-8. Rectangles are (left, bottom,
//   right, top) in points from the bottom left of the unrotated page.
#ifndef PLAIN_OPEN_PDF_BRIDGE_H
#define PLAIN_OPEN_PDF_BRIDGE_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define POP_OK 0
#define POP_FAILED 1
#define POP_PASSWORD_REQUIRED 2
#define POP_WRONG_PASSWORD 3
#define POP_NO_DOCUMENT 4
#define POP_BAD_ARGUMENT 5
#define POP_PANIC 6

// Bytes handed to the app; data is NULL when length is 0.
typedef struct PopBuffer {
    uint8_t *data;
    size_t length;
} PopBuffer;

// Frees a buffer this library handed out. Free each buffer once.
void pop_buffer_free(PopBuffer buffer);

// The bridge's version, such as "0.1.0". Do not free it.
const char *pop_bridge_version(void);

// The built-in OCR model's identifier, such as "english-1", as text.
int32_t pop_ocr_model_id(PopBuffer *out, PopBuffer *error);

// Opening and closing. `password` may be NULL.
int32_t pop_document_open(const char *path, const char *password,
                          uint64_t *document, PopBuffer *error);
int32_t pop_document_open_data(const uint8_t *data, size_t length,
                               const char *password, uint64_t *document,
                               PopBuffer *error);
int32_t pop_document_new(uint64_t *document, PopBuffer *error);
void pop_document_close(uint64_t document);

// JSON {"version", "page_count", "encryption", "permissions"}.
int32_t pop_document_summary(uint64_t document, PopBuffer *out,
                             PopBuffer *error);
// JSON [{"media_box", "crop_box", "rotation", "width", "height"}].
int32_t pop_document_pages(uint64_t document, PopBuffer *out,
                           PopBuffer *error);
// Between a page's own space and the page as displayed (points from its top
// left, vertical axis down).
int32_t pop_page_to_view(uint64_t document, size_t page_index, double x,
                         double y, double *view_x, double *view_y,
                         PopBuffer *error);
int32_t pop_page_from_view(uint64_t document, size_t page_index,
                           double view_x, double view_y, double *x, double *y,
                           PopBuffer *error);

// Information dictionary: a JSON object by key, such as "Title". A NULL
// value removes an entry.
int32_t pop_document_information(uint64_t document, PopBuffer *out,
                                 PopBuffer *error);
int32_t pop_document_set_information(uint64_t document, const char *key,
                                     const char *value, PopBuffer *error);
// XMP metadata as text; `found` is 0 when there is none. NULL removes it.
int32_t pop_document_xmp_metadata(uint64_t document, int32_t *found,
                                  PopBuffer *out, PopBuffer *error);
int32_t pop_document_set_xmp_metadata(uint64_t document, const char *xmp,
                                      PopBuffer *error);

// Outline (bookmarks): JSON [{"level", "title", "page", "view"}].
int32_t pop_document_outline(uint64_t document, PopBuffer *out,
                             PopBuffer *error);
// Replacing the outline: begin, add each item in reading order, commit.
// `page` is negative for an item that leads nowhere. `fit` is NULL for the
// top of the page, or "XYZ", "Fit", "FitH", "FitV", "FitB", "FitBH",
// "FitBV" with `left`, `top` and `zoom`, NaN for a value left out.
int32_t pop_outline_begin(uint64_t document, PopBuffer *error);
int32_t pop_outline_add(uint64_t document, size_t level, const char *title,
                        int64_t page, const char *fit, double left,
                        double top, double zoom, PopBuffer *error);
int32_t pop_outline_commit(uint64_t document, PopBuffer *error);

// JSON [{"rectangle", "kind", "page", "uri", "file", "name", "view"}];
// "kind" is "page", "uri", "remote", "launch" or "named".
int32_t pop_page_links(uint64_t document, size_t page_index, PopBuffer *out,
                       PopBuffer *error);
// JSON {"page", "view"}, or the JSON text null.
int32_t pop_document_named_destination(uint64_t document, const char *name,
                                       PopBuffer *out, PopBuffer *error);

// Embedded files: JSON [{"name", "file_name", "description"}].
int32_t pop_document_attachments(uint64_t document, PopBuffer *out,
                                 PopBuffer *error);
int32_t pop_document_attachment_data(uint64_t document, const char *name,
                                     int32_t *found, PopBuffer *out,
                                     PopBuffer *error);
int32_t pop_document_add_attachment(uint64_t document, const char *name,
                                    const uint8_t *data, size_t length,
                                    const char *file_name,
                                    const char *description,
                                    PopBuffer *error);
int32_t pop_document_remove_attachment(uint64_t document, const char *name,
                                       int32_t *removed, PopBuffer *error);

// Text of a page: plain text; JSON words [left, bottom, right, top, text,
// block, line, word]; JSON spans {"text", "bounds", "x", "y", "font",
// "size", "color"}; JSON search hits, a list of rectangles for each.
int32_t pop_page_text(uint64_t document, size_t page_index, PopBuffer *out,
                      PopBuffer *error);
int32_t pop_page_words(uint64_t document, size_t page_index, PopBuffer *out,
                       PopBuffer *error);
int32_t pop_page_spans(uint64_t document, size_t page_index, PopBuffer *out,
                       PopBuffer *error);
int32_t pop_page_search(uint64_t document, size_t page_index,
                        const char *needle, PopBuffer *out, PopBuffer *error);

// A TrueType font for text whose own font cannot be drawn.
int32_t pop_document_set_fallback_font(uint64_t document, const uint8_t *data,
                                       size_t length, int32_t *usable,
                                       PopBuffer *error);
// RGBA pixels, rows from the top, of a rectangle of the page's image at
// `scale` pixels per point. A width and height of 0 give the whole page.
int32_t pop_page_render(uint64_t document, size_t page_index, double scale,
                        size_t left, size_t top, size_t width, size_t height,
                        size_t *out_width, size_t *out_height,
                        PopBuffer *pixels, PopBuffer *error);
// OCR of a scanned page: JSON [left, bottom, right, top, text, block, line,
// word, confidence].
int32_t pop_page_recognize(uint64_t document, size_t page_index, double dpi,
                           PopBuffer *out, PopBuffer *error);
int32_t pop_document_unreadable_objects(uint64_t document, size_t *count,
                                        PopBuffer *error);

// Changing pages.
int32_t pop_page_set_rotation(uint64_t document, size_t page_index,
                              int32_t degrees, PopBuffer *error);
int32_t pop_document_insert_blank_page(uint64_t document, size_t page_index,
                                       double width, double height,
                                       PopBuffer *error);
int32_t pop_page_break(uint64_t document, size_t page_index, double height,
                       PopBuffer *error);
int32_t pop_document_select_pages(uint64_t document, const size_t *indexes,
                                  size_t count, PopBuffer *error);
// Joins the pages into one tall page. `counts` takes three numbers: pages
// now, original pages placed, blank pages left out.
int32_t pop_document_join_pages(uint64_t document, int32_t trim_blank_space,
                                double gap, size_t *counts, PopBuffer *error);
// Areas are four numbers each. JSON counts: "glyphs", "images", "graphics",
// "kept_images", "still_used", "annotations", "kept_forms".
int32_t pop_page_redact(uint64_t document, size_t page_index,
                        const double *area_values, size_t value_count,
                        int32_t fill, double red, double green, double blue,
                        int32_t annotations, PopBuffer *out, PopBuffer *error);
int32_t pop_text_width(const char *text, const char *font, double size,
                       double *width, PopBuffer *error);
int32_t pop_page_insert_text(uint64_t document, size_t page_index, double x,
                             double y, const char *text, const char *font,
                             double size, double red, double green,
                             double blue, double *width, PopBuffer *error);

// Saving: the bytes of a new file. Permission bits from bit 0: print,
// modify, copy, annotate, fill forms, extract for accessibility, assemble,
// print in high quality.
int32_t pop_document_save(uint64_t document, PopBuffer *out, PopBuffer *error);
int32_t pop_document_save_decrypted(uint64_t document, PopBuffer *out,
                                    PopBuffer *error);
int32_t pop_document_save_encrypted(uint64_t document,
                                    const char *user_password,
                                    const char *owner_password,
                                    uint32_t permissions, PopBuffer *out,
                                    PopBuffer *error);

#ifdef __cplusplus
}
#endif

#endif
