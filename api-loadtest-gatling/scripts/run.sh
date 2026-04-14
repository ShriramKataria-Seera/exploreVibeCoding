#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

exec mvn -q gatling:test \
  -Dgatling.simulationClass=simulations.CurlSimulation \
  "$@"

