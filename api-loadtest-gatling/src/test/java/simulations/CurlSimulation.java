package simulations;

import java.time.Duration;
import java.util.Map;

import io.gatling.javaapi.core.Simulation;
import io.gatling.javaapi.core.ScenarioBuilder;
import io.gatling.javaapi.http.HttpProtocolBuilder;

import static io.gatling.javaapi.core.CoreDsl.*;
import static io.gatling.javaapi.http.HttpDsl.*;

public class CurlSimulation extends Simulation {

  private final int usersPerSec = Math.max(1, Integer.getInteger("usersPerSec", 5));
  private final int rampSeconds = Math.max(1, Integer.getInteger("rampSeconds", 10));
  private final int durationSeconds = Math.max(1, Integer.getInteger("durationSeconds", 60));

  private final HttpProtocolBuilder httpProtocol = http
    .baseUrl("https://httpbin.org");

  private static final Map<CharSequence, String> HEADERS = Map.ofEntries(
    Map.entry("Content-Type", "application/json"),
    Map.entry("Accept", "application/json")
  );

  private final ScenarioBuilder scn = scenario("curl")
    .exec(
      http("curl_request")
        .post("/post?hello=world")
        .headers(HEADERS)
        .body(StringBody("{\"name\":\"test\"}"))
    );

  {
    setUp(
      scn.injectOpen(
        rampUsersPerSec(1).to(usersPerSec).during(Duration.ofSeconds(rampSeconds)),
        constantUsersPerSec(usersPerSec).during(Duration.ofSeconds(durationSeconds))
      )
    ).protocols(httpProtocol);
  }
}
