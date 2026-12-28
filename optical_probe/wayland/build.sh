#!/bin/bash
set -eu
cd "$(dirname "$0")"
mkdir -p ../../build
xml=wlr-gamma-control-unstable-v1.xml
wayland-scanner client-header "$xml" ../../build/gamma.h
wayland-scanner private-code "$xml" ../../build/gamma-protocol.c
cc -std=c11 -O2 -Wall -Werror -I../../build gamma.c ../../build/gamma-protocol.c \
  -o ../../build/itek-gamma $(pkg-config --cflags --libs wayland-client)
