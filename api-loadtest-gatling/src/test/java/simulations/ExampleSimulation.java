package simulations;

import java.time.Duration;

import io.gatling.javaapi.core.Simulation;
import io.gatling.javaapi.core.ScenarioBuilder;
import io.gatling.javaapi.http.HttpProtocolBuilder;

import static io.gatling.javaapi.core.CoreDsl.*;
import static io.gatling.javaapi.http.HttpDsl.*;

public class ExampleSimulation extends Simulation {

  private final int usersPerSec = 1;

  private final HttpProtocolBuilder httpProtocol = http.baseUrl("https://httpbin.org");

  private final ScenarioBuilder scn =
      scenario("example")
          .exec(http("get").get("/get"));

  {
    setUp(
        scn.injectOpen(constantUsersPerSec(usersPerSec).during(Duration.ofSeconds(5)))
    ).protocols(httpProtocol);
  }
}

