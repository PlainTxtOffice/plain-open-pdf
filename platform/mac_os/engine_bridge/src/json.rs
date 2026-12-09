//! A small JSON writer: the bridge hands structured results to Swift as JSON
//! text, which `JSONDecoder` reads, so the crate needs no dependency for it.

use std::fmt::Write;

/// JSON text being written.
#[derive(Default)]
pub struct Json {
    text: String,
    /// Whether the value being written at each open level already has a
    /// member, so the next one needs a comma.
    started: Vec<bool>,
}

impl Json {
    /// An empty writer.
    pub fn new() -> Self {
        Self::default()
    }

    /// The text written.
    pub fn finish(self) -> String {
        self.text
    }

    fn separate(&mut self) {
        if let Some(started) = self.started.last_mut() {
            if *started {
                self.text.push(',');
            }
            *started = true;
        }
    }

    /// Start an array as the next value.
    pub fn begin_array(&mut self) {
        self.separate();
        self.text.push('[');
        self.started.push(false);
    }

    /// End the array begun last.
    pub fn end_array(&mut self) {
        self.started.pop();
        self.text.push(']');
    }

    /// Start an object as the next value.
    pub fn begin_object(&mut self) {
        self.separate();
        self.text.push('{');
        self.started.push(false);
    }

    /// End the object begun last.
    pub fn end_object(&mut self) {
        self.started.pop();
        self.text.push('}');
    }

    /// Write an object member's name; its value is written next.
    pub fn key(&mut self, name: &str) {
        self.separate();
        self.push_string(name);
        self.text.push(':');
        // The value that follows must not write a comma of its own.
        if let Some(started) = self.started.last_mut() {
            *started = false;
        }
    }

    /// Write a quoted string with its escapes, without a separator.
    fn push_string(&mut self, value: &str) {
        self.text.push('"');
        for character in value.chars() {
            match character {
                '"' => self.text.push_str("\\\""),
                '\\' => self.text.push_str("\\\\"),
                '\n' => self.text.push_str("\\n"),
                '\r' => self.text.push_str("\\r"),
                '\t' => self.text.push_str("\\t"),
                control if (control as u32) < 0x20 => {
                    let _ = write!(self.text, "\\u{:04x}", control as u32);
                }
                other => self.text.push(other),
            }
        }
        self.text.push('"');
    }

    /// Write a string value.
    pub fn string(&mut self, value: &str) {
        self.separate();
        self.push_string(value);
    }

    /// Write a number; one that is not finite is written as null.
    pub fn number(&mut self, value: f64) {
        self.separate();
        if value.is_finite() {
            let _ = write!(self.text, "{value}");
        } else {
            self.text.push_str("null");
        }
    }

    /// Write a whole number.
    pub fn integer(&mut self, value: usize) {
        self.separate();
        let _ = write!(self.text, "{value}");
    }

    /// Write true or false.
    pub fn boolean(&mut self, value: bool) {
        self.separate();
        self.text.push_str(if value { "true" } else { "false" });
    }

    /// Write null.
    pub fn null(&mut self) {
        self.separate();
        self.text.push_str("null");
    }

    /// Write a string, or null when there is none.
    pub fn optional_string(&mut self, value: Option<&str>) {
        match value {
            Some(value) => self.string(value),
            None => self.null(),
        }
    }

    /// Write a number, or null when there is none.
    pub fn optional_number(&mut self, value: Option<f64>) {
        match value {
            Some(value) => self.number(value),
            None => self.null(),
        }
    }

    /// Write a whole number, or null when there is none.
    pub fn optional_integer(&mut self, value: Option<usize>) {
        match value {
            Some(value) => self.integer(value),
            None => self.null(),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::Json;

    #[test]
    fn writes_nested_values_with_commas_and_escapes() {
        let mut json = Json::new();
        json.begin_object();
        json.key("name");
        json.string("a \"b\"\n\u{1}");
        json.key("list");
        json.begin_array();
        json.integer(1);
        json.number(2.5);
        json.null();
        json.begin_array();
        json.end_array();
        json.end_array();
        json.key("ok");
        json.boolean(true);
        json.end_object();
        assert_eq!(
            json.finish(),
            "{\"name\":\"a \\\"b\\\"\\n\\u0001\",\"list\":[1,2.5,null,[]],\"ok\":true}"
        );
    }
}
