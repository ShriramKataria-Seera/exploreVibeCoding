package com.example.loadtest.curl;

import java.net.URI;
import java.net.URISyntaxException;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;

final class CurlParser {

  static CurlRequest parse(List<String> tokens) {
    if (tokens.isEmpty()) {
      throw new IllegalArgumentException("Empty curl command.");
    }

    String method = "GET";
    boolean forceGet = false;
    final List<String> dataParts = new ArrayList<>();
    final Map<String, String> headers = new LinkedHashMap<>();
    String user = null;
    String password = null;
    String url = null;

    for (int i = 0; i < tokens.size(); i++) {
      String t = tokens.get(i);
      if (i == 0 && "curl".equals(t)) {
        continue;
      }

      if ("--url".equals(t)) {
        url = requireNext(tokens, ++i, "--url");
        continue;
      }

      if ("-X".equals(t) || "--request".equals(t)) {
        method = requireNext(tokens, ++i, t).toUpperCase(Locale.ROOT);
        continue;
      }
      if (t.startsWith("-X") && t.length() > 2) {
        method = t.substring(2).toUpperCase(Locale.ROOT);
        continue;
      }

      if ("-G".equals(t)) {
        forceGet = true;
        method = "GET";
        continue;
      }

      if ("-I".equals(t) || "--head".equals(t)) {
        method = "HEAD";
        continue;
      }

      if ("-H".equals(t) || "--header".equals(t)) {
        String headerLine = requireNext(tokens, ++i, t);
        addHeader(headers, headerLine);
        continue;
      }
      if (t.startsWith("-H") && t.length() > 2) {
        addHeader(headers, t.substring(2));
        continue;
      }

      if ("-b".equals(t) || "--cookie".equals(t)) {
        String cookie = requireNext(tokens, ++i, t);
        // Basic support: attach as Cookie header.
        headers.merge("Cookie", cookie, (a, b) -> a + "; " + b);
        continue;
      }

      if ("-u".equals(t) || "--user".equals(t)) {
        String userInfo = requireNext(tokens, ++i, t);
        int idx = userInfo.indexOf(':');
        if (idx >= 0) {
          user = userInfo.substring(0, idx);
          password = userInfo.substring(idx + 1);
        } else {
          user = userInfo;
          password = "";
        }
        continue;
      }

      if (isDataFlag(t)) {
        String data = requireNext(tokens, ++i, t);
        dataParts.add(data);
        // curl switches to POST when sending data unless -G forces GET.
        if (!forceGet && "GET".equals(method)) {
          method = "POST";
        }
        continue;
      }

      if (t.startsWith("-")) {
        // Ignore other curl flags for now (silent, compressed, insecure, etc.)
        continue;
      }

      // Assume first non-flag token is the URL if not yet set.
      if (url == null) {
        url = t;
      }
    }

    if (url == null) {
      throw new IllegalArgumentException("Could not find URL in curl command.");
    }

    String body = dataParts.isEmpty() ? null : String.join("&", dataParts);

    ParsedUrl parsedUrl = parseUrl(url);
    String finalPath = parsedUrl.pathAndQuery;
    if (forceGet && body != null && !body.isBlank()) {
      finalPath = appendQuery(finalPath, body);
      body = null;
      method = "GET";
    }

    return new CurlRequest(method, parsedUrl.baseUrl, finalPath, headers, body, user, password);
  }

  private static boolean isDataFlag(String t) {
    return "-d".equals(t)
        || "--data".equals(t)
        || "--data-raw".equals(t)
        || "--data-binary".equals(t)
        || "--data-urlencode".equals(t);
  }

  private static String appendQuery(String pathAndQuery, String extraQuery) {
    if (extraQuery == null || extraQuery.isBlank()) {
      return pathAndQuery;
    }
    if (pathAndQuery.contains("?")) {
      if (pathAndQuery.endsWith("?") || pathAndQuery.endsWith("&")) {
        return pathAndQuery + extraQuery;
      }
      return pathAndQuery + "&" + extraQuery;
    }
    return pathAndQuery + "?" + extraQuery;
  }

  private static void addHeader(Map<String, String> headers, String headerLine) {
    int idx = headerLine.indexOf(':');
    if (idx < 0) {
      String name = headerLine.trim();
      headers.merge(name, "", (a, b) -> a.isEmpty() ? b : a);
      return;
    }
    String name = headerLine.substring(0, idx).trim();
    String value = headerLine.substring(idx + 1).trim();
    headers.merge(name, value, (a, b) -> a + ", " + b);
  }

  private static String requireNext(List<String> tokens, int idx, String flag) {
    if (idx >= tokens.size()) {
      throw new IllegalArgumentException("Missing value for " + flag);
    }
    return tokens.get(idx);
  }

  private static ParsedUrl parseUrl(String rawUrl) {
    String url = rawUrl.trim();
    if (!url.contains("://")) {
      url = "http://" + url;
    }
    try {
      URI uri = new URI(url);
      String scheme = uri.getScheme();
      String host = uri.getHost();
      int port = uri.getPort();

      if (scheme == null || host == null) {
        throw new IllegalArgumentException("Invalid URL: " + rawUrl);
      }

      boolean includePort = port != -1 && !isDefaultPort(scheme, port);
      String baseUrl = scheme + "://" + host + (includePort ? ":" + port : "");

      String rawPath = uri.getRawPath();
      if (rawPath == null || rawPath.isEmpty()) {
        rawPath = "/";
      }
      String rawQuery = uri.getRawQuery();
      String pathAndQuery = rawPath + (rawQuery == null || rawQuery.isEmpty() ? "" : "?" + rawQuery);

      return new ParsedUrl(baseUrl, pathAndQuery);
    } catch (URISyntaxException e) {
      throw new IllegalArgumentException("Invalid URL: " + rawUrl, e);
    }
  }

  private static boolean isDefaultPort(String scheme, int port) {
    return ("http".equalsIgnoreCase(scheme) && port == 80) || ("https".equalsIgnoreCase(scheme) && port == 443);
  }

  private static final class ParsedUrl {
    final String baseUrl;
    final String pathAndQuery;

    ParsedUrl(String baseUrl, String pathAndQuery) {
      this.baseUrl = baseUrl;
      this.pathAndQuery = pathAndQuery;
    }
  }
}
