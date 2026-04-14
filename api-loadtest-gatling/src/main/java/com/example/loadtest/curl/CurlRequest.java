package com.example.loadtest.curl;

import java.util.Map;

final class CurlRequest {
  final String method;
  final String baseUrl;
  final String pathAndQuery;
  final Map<String, String> headers;
  final String body;
  final String basicAuthUser;
  final String basicAuthPassword;

  CurlRequest(
      String method,
      String baseUrl,
      String pathAndQuery,
      Map<String, String> headers,
      String body,
      String basicAuthUser,
      String basicAuthPassword) {
    this.method = method;
    this.baseUrl = baseUrl;
    this.pathAndQuery = pathAndQuery;
    this.headers = headers;
    this.body = body;
    this.basicAuthUser = basicAuthUser;
    this.basicAuthPassword = basicAuthPassword;
  }
}

