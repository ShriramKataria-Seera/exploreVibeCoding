package com.example.loadtest.curl;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.List;

public final class Curl2Gatling {

  public static void main(String[] args) throws Exception {
    Args parsed = Args.parse(args);
    if (parsed.help) {
      printHelp();
      return;
    }

    String curlText = readCurlText(parsed);
    if (curlText == null || curlText.trim().isEmpty()) {
      throw new IllegalArgumentException("No curl input provided. Use --curl, --curlFile, or pipe via stdin.");
    }

    List<String> tokens = ShellTokenizer.tokenize(curlText.trim());
    CurlRequest request = CurlParser.parse(tokens);

    String simulationSource =
        GatlingJavaSimulationWriter.writeSimulation(parsed.pkg, parsed.className, request);

    Path out = Paths.get(parsed.out);
    Path parent = out.toAbsolutePath().getParent();
    if (parent != null) {
      Files.createDirectories(parent);
    }
    Files.writeString(out, simulationSource, StandardCharsets.UTF_8);
  }

  private static String readCurlText(Args parsed) throws IOException {
    if (parsed.curl != null) {
      return parsed.curl;
    }
    if (parsed.curlFile != null) {
      return Files.readString(Path.of(parsed.curlFile), StandardCharsets.UTF_8);
    }
    // If nothing specified, read stdin (if any).
    if (System.in.available() > 0) {
      StringBuilder sb = new StringBuilder();
      try (BufferedReader br = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8))) {
        String line;
        while ((line = br.readLine()) != null) {
          sb.append(line).append('\n');
        }
      }
      return sb.toString();
    }
    return null;
  }

  private static void printHelp() {
    System.out.println("curl -> Gatling Java DSL generator");
    System.out.println();
    System.out.println("Usage:");
    System.out.println("  mvn -q -DskipTests exec:java \\");
    System.out.println("    -Dexec.mainClass=com.example.loadtest.curl.Curl2Gatling \\");
    System.out.println("    -Dexec.args=\"--curlFile curl.txt --out src/test/java/simulations/CurlSimulation.java\"");
    System.out.println();
    System.out.println("Options:");
    System.out.println("  --curl <text>         Curl command as a single string");
    System.out.println("  --curlFile <path>     File containing the curl command");
    System.out.println("  --out <path>          Output .java path (default: src/test/java/simulations/CurlSimulation.java)");
    System.out.println("  --package <name>      Java package for Simulation (default: simulations)");
    System.out.println("  --className <name>    Java class name (default: CurlSimulation)");
    System.out.println("  --help                Show help");
  }

  private static final class Args {
    final boolean help;
    final String curl;
    final String curlFile;
    final String out;
    final String pkg;
    final String className;

    private Args(boolean help, String curl, String curlFile, String out, String pkg, String className) {
      this.help = help;
      this.curl = curl;
      this.curlFile = curlFile;
      this.out = out;
      this.pkg = pkg;
      this.className = className;
    }

    static Args parse(String[] args) {
      boolean help = false;
      String curl = null;
      String curlFile = null;
      String out = "src/test/java/simulations/CurlSimulation.java";
      String pkg = "simulations";
      String className = "CurlSimulation";

      for (int i = 0; i < args.length; i++) {
        String a = args[i];
        switch (a) {
          case "--help":
          case "-h":
            help = true;
            break;
          case "--curl":
            curl = requireValue(args, ++i, "--curl");
            break;
          case "--curlFile":
            curlFile = requireValue(args, ++i, "--curlFile");
            break;
          case "--out":
            out = requireValue(args, ++i, "--out");
            break;
          case "--package":
            pkg = requireValue(args, ++i, "--package");
            break;
          case "--className":
            className = requireValue(args, ++i, "--className");
            break;
          default:
            throw new IllegalArgumentException("Unknown argument: " + a);
        }
      }

      return new Args(help, curl, curlFile, out, pkg, className);
    }

    private static String requireValue(String[] args, int idx, String name) {
      if (idx >= args.length) {
        throw new IllegalArgumentException("Missing value for " + name);
      }
      return args[idx];
    }
  }
}

