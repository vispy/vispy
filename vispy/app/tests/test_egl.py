"""Native EGL canvas lifetime tests."""
import os

import pytest

from vispy import app, config


@pytest.fixture
def egl_app():
    if os.environ.get('_VISPY_TESTING_APP') not in (None, 'egl'):
        pytest.skip('Requires EGL')
    from vispy.app.backends import _egl
    if not _egl.available:
        pytest.skip(_egl.why_not)
    egl = _egl.egl
    apis = egl.eglQueryString(_egl._EGL_DISPLAY, egl.EGL_CLIENT_APIS).split()
    original = config['gl_backend']
    if b'OpenGL' not in apis:
        config['gl_backend'] = 'es2'
    application = app.Application('egl')
    try:
        yield application
    finally:
        application.quit()
        config['gl_backend'] = original


@pytest.mark.vispy_app_test
def test_close_egl_context(egl_app):
    backend = egl_app.backend_module
    egl = backend.egl
    first = app.Canvas(app=egl_app, size=(8, 8))
    second = app.Canvas(app=egl_app, size=(8, 8))
    retired = first._backend._native_context
    first.close()

    surface = second._backend._surface
    with pytest.raises(RuntimeError, match='Could not make the context current'):
        egl.eglMakeCurrent(backend._EGL_DISPLAY, surface, surface, retired)
    assert egl.eglGetCurrentSurface(egl.EGL_DRAW) == surface.value
    assert first._backend not in backend._get_egl_windows()
    second.close()
    second.size = 10, 10
    assert second._backend._surface is None
    assert egl.eglGetCurrentSurface(egl.EGL_DRAW) is None
    assert second._backend not in backend._get_egl_windows()


@pytest.mark.vispy_app_test
def test_resize_egl_canvas(egl_app):
    backend = egl_app.backend_module
    egl = backend.egl
    first = app.Canvas(app=egl_app, size=(8, 8))
    second = app.Canvas(app=egl_app, size=(8, 8))
    first.size = 10, 10
    assert egl.eglGetCurrentSurface(egl.EGL_DRAW) == second._backend._surface.value
    second.size = 12, 12
    surface = second._backend._surface
    assert egl.eglGetCurrentSurface(egl.EGL_DRAW) == surface.value
    with pytest.raises((ValueError, RuntimeError)):
        second.size = -1, 8
    assert second.size == (12, 12)
    assert egl.eglGetCurrentSurface(egl.EGL_DRAW) == surface.value
    second.close()
    assert egl.eglGetCurrentSurface(egl.EGL_DRAW) is None


@pytest.mark.vispy_app_test
def test_run_until_last_egl_canvas_closes(egl_app, monkeypatch):
    first = app.Canvas(app=egl_app, size=(8, 8))
    second = app.Canvas(app=egl_app, size=(8, 8))
    pending = [second, first]

    def close_one():
        pending.pop().close()

    monkeypatch.setattr(egl_app._backend, '_vispy_process_events', close_one)
    egl_app.run(allow_interactive=False)
    assert not pending
    egl_app.run(allow_interactive=False)
