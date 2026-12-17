"""Tests for `blender_render` targets which must fail to build."""

load("@bazel_skylib//lib:unittest.bzl", "analysistest", "asserts")

def _transparent_jpeg_failure_test_impl(ctx):
    env = analysistest.begin(ctx)
    asserts.expect_failure(env, "requires a format with an alpha channel but `format` is `jpeg`")
    return analysistest.end(env)

def _eevee_device_failure_test_impl(ctx):
    env = analysistest.begin(ctx)
    asserts.expect_failure(env, "can only be set for the `cycles` engine")
    return analysistest.end(env)

eevee_device_failure_test = analysistest.make(
    _eevee_device_failure_test_impl,
    expect_failure = True,
)

transparent_jpeg_failure_test = analysistest.make(
    _transparent_jpeg_failure_test_impl,
    expect_failure = True,
)
