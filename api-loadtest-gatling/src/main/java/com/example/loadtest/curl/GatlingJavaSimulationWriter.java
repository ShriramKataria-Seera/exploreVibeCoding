package com.example.loadtest.curl;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.StringJoiner;

final class GatlingJavaSimulationWriter {

  static String writeSimulation(String pkg, String className, CurlRequest request) {
    Objects.requireNonNull(pkg, "package");
    Objects.requireNonNull(className, "className");
    Objects.requireNonNull(request, "request");

    String httpCall = renderHttpCall(request);
    String headersBlock = renderHeaders(request.headers);
    String bodyBlock = renderBody(request);
    String authBlock = renderBasicAuth(request);

    StringBuilder sb = new StringBuilder();
    sb.append("package ").append(pkg).append(";\n\n");
    sb.append("import java.time.Duration;\n");
    sb.append("import java.util.Map;\n\n");
    sb.append("import io.gatling.javaapi.core.Simulation;\n");
    sb.append("import io.gatling.javaapi.core.ScenarioBuilder;\n");
    sb.append("import io.gatling.javaapi.http.HttpProtocolBuilder;\n\n");
    sb.append("import static io.gatling.javaapi.core.CoreDsl.*;\n");
    sb.append("import static io.gatling.javaapi.http.HttpDsl.*;\n\n");

    sb.append("public class ").append(className).append(" extends Simulation {\n\n");
    sb.append("  private final int usersPerSec = Math.max(1, Integer.getInteger(\"usersPerSec\", 5));\n");
    sb.append("  private final int rampSeconds = Math.max(1, Integer.getInteger(\"rampSeconds\", 10));\n");
    sb.append("  private final int durationSeconds = Math.max(1, Integer.getInteger(\"durationSeconds\", 60));\n\n");

    sb.append("  private final HttpProtocolBuilder httpProtocol = http\n");
    sb.append("    .baseUrl(\"").append(JavaStringEscaper.escape(request.baseUrl)).append("\");\n\n");

    sb.append(headersBlock).append("\n");

    sb.append("  private final ScenarioBuilder scn = scenario(\"curl\")\n");
    sb.append("    .exec(\n");
    sb.append("      http(\"curl_request\")\n");
    sb.append("        .").append(httpCall).append("\n");
    if (!authBlock.isEmpty()) {
      sb.append(authBlock);
    }
    sb.append("        .headers(HEADERS)\n");
    if (!bodyBlock.isEmpty()) {
      sb.append(bodyBlock);
    }
    sb.append("    );\n\n");

    sb.append("  {\n");
    sb.append("    setUp(\n");
    sb.append("      scn.injectOpen(\n");
    sb.append("        rampUsersPerSec(1).to(usersPerSec).during(Duration.ofSeconds(rampSeconds)),\n");
    sb.append("        constantUsersPerSec(usersPerSec).during(Duration.ofSeconds(durationSeconds))\n");
    sb.append("      )\n");
    sb.append("    ).protocols(httpProtocol);\n");
    sb.append("  }\n");
    sb.append("}\n");

    return sb.toString();
  }

  private static String renderHeaders(Map<String, String> headers) {
    if (headers == null || headers.isEmpty()) {
      return "  private static final Map<CharSequence, String> HEADERS = Map.<CharSequence, String>of();\n";
    }
    List<String> entries = new ArrayList<>();
    for (Map.Entry<String, String> e : headers.entrySet()) {
      entries.add(
          "    Map.entry(\""
              + JavaStringEscaper.escape(e.getKey())
              + "\", \""
              + JavaStringEscaper.escape(e.getValue())
              + "\")");
    }
    StringJoiner joiner = new StringJoiner(",\n");
    for (String entry : entries) {
      joiner.add(entry);
    }
    return "  private static final Map<CharSequence, String> HEADERS = Map.ofEntries(\n"
        + joiner
        + "\n"
        + "  );\n";
  }

  private static String renderHttpCall(CurlRequest request) {
    String m = request.method.toUpperCase();
    String path = "\"" + JavaStringEscaper.escape(request.pathAndQuery) + "\"";
    switch (m) {
      case "GET":
        return "get(" + path + ")";
      case "POST":
        return "post(" + path + ")";
      case "PUT":
        return "put(" + path + ")";
      case "DELETE":
        return "delete(" + path + ")";
      case "PATCH":
        return "patch(" + path + ")";
      case "HEAD":
        return "head(" + path + ")";
      case "OPTIONS":
        return "options(" + path + ")";
      default:
        throw new IllegalArgumentException("Unsupported HTTP method for generation: " + request.method);
    }
  }

  private static String renderBody(CurlRequest request) {
    if (request.body == null || request.body.isBlank()) {
      return "";
    }
    String bodyLiteral = JavaStringEscaper.escape(request.body);
    return "        .body(StringBody(\"" + bodyLiteral + "\"))\n";
  }

  private static String renderBasicAuth(CurlRequest request) {
    if (request.basicAuthUser == null) {
      return "";
    }
    String u = JavaStringEscaper.escape(request.basicAuthUser);
    String p = JavaStringEscaper.escape(request.basicAuthPassword == null ? "" : request.basicAuthPassword);
    return "        .basicAuth(\"" + u + "\", \"" + p + "\")\n";
  }
}
