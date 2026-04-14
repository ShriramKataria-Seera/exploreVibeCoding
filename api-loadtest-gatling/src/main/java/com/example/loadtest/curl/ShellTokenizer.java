package com.example.loadtest.curl;

import java.util.ArrayList;
import java.util.List;

final class ShellTokenizer {

  static List<String> tokenize(String input) {
    List<String> tokens = new ArrayList<>();
    StringBuilder current = new StringBuilder();

    boolean inSingle = false;
    boolean inDouble = false;
    boolean escaping = false;

    for (int i = 0; i < input.length(); i++) {
      char c = input.charAt(i);

      if (escaping) {
        current.append(c);
        escaping = false;
        continue;
      }

      if (!inSingle && c == '\\') {
        // In normal/double quotes, backslash escapes next char.
        escaping = true;
        continue;
      }

      if (inSingle) {
        if (c == '\'') {
          inSingle = false;
        } else {
          current.append(c);
        }
        continue;
      }

      if (inDouble) {
        if (c == '"') {
          inDouble = false;
        } else {
          current.append(c);
        }
        continue;
      }

      if (Character.isWhitespace(c)) {
        if (current.length() > 0) {
          tokens.add(current.toString());
          current.setLength(0);
        }
        continue;
      }

      if (c == '\'') {
        inSingle = true;
        continue;
      }
      if (c == '"') {
        inDouble = true;
        continue;
      }

      current.append(c);
    }

    if (escaping) {
      // Trailing backslash, treat it literally.
      current.append('\\');
    }
    if (inSingle || inDouble) {
      throw new IllegalArgumentException("Unterminated quote in curl input.");
    }

    if (current.length() > 0) {
      tokens.add(current.toString());
    }
    return tokens;
  }
}

