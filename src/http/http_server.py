import logging
import socket
import click
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
import uvicorn
from src.http.routes.routeable import routeable
from src import utils

logger = utils.get_logger()


class http_server:
    """A simple http server using FastAPI. Can be started using different routes.
    """
    # The game's HTTP plugin (libcurl) calls http://localhost, which Windows resolves to ::1 first, and Windows
    # takes two seconds to refuse a loopback connection nobody listens on - so with the server on 127.0.0.1 alone,
    # libcurl waited out its 200 ms fallback timer on every request before trying IPv4. Both loopback addresses
    # are listened on; neither is reachable from another machine.
    LOOPBACK_HOSTS = ("127.0.0.1", "::1")
    # stop.bat sends it with its request to close. A web page open in a browser can send the server a plain request,
    # but not one with a header of its own (the browser asks the server first, and it is not answered): a page
    # cannot close the server.
    STOP_HEADER = "X-Mantella-Stop"
    # an open request (the game waiting for a line) holds a closing server up this long at most
    CLOSING_SECONDS = 5

    def __init__(self) -> None:
        self.__app = FastAPI()
        self.__server: uvicorn.Server | None = None

        ### Deactivate the logging to console by FastAPI
        log = logging.getLogger('werkzeug')
        log.setLevel(logging.ERROR)

        def secho(text, file=None, nl=None, err=None, color=None, **styles):
            pass

        def echo(text, file=None, nl=None, err=None, color=None, **styles):
            pass

        click.echo = echo
        click.secho = secho
        ### End of deactivate logging

    @property
    def app(self) -> FastAPI:
        return self.__app

    def _setup_routes(self, routes: list[routeable]):
        """Sets up the provided server routes
        
        Args:
            routes (list[routeable]): The list of routes to set up
        """
        self._add_stop_route()
        for route in routes:
            route.add_route_to_server(self.__app)
        return self.__app

    def _add_stop_route(self):
        """POST /stop closes the server the way Ctrl+C does: start() returns and the clean-up on exit runs."""
        @self.__app.post("/stop")
        def stop_request(request: Request):
            if request.headers.get(self.STOP_HEADER) != "1":
                return JSONResponse({"stopping": False}, status_code=403)
            logger.log(24, "Mantella was asked to close (stop.bat): closing")
            self.stop()
            return {"stopping": True}

    def start(self, port: int, routes: list[routeable], play_startup_sound: bool, show_debug: bool = False):
        """Starts the server and sets up the provided routes

        Args:
            routes (list[routeable]): The list of routes to start
            show_debug (bool, optional): should debug output be shown
        """
        self._setup_routes(routes)

        if play_startup_sound:
            utils.play_mantella_ready_sound()
        
        logger.log(24, '\nConversations not starting when you select an NPC? See here:')
        logger.log(25, 'https://art-from-the-machine.github.io/Mantella/pages/issues_qna')
        logger.log(24, '\nWaiting for player to select an NPC...')

        sockets = self._loopback_sockets(port)
        self.__server = uvicorn.Server(uvicorn.Config(self.__app, port=port,
                                                     timeout_graceful_shutdown=self.CLOSING_SECONDS))
        self.__server.run(sockets=sockets)

    def stop(self):
        """Asks a running server to finish (it returns from start)"""
        if self.__server:
            self.__server.should_exit = True

    def _loopback_sockets(self, port: int) -> list[socket.socket]:
        """A listening socket on each loopback address. IPv4 is required; IPv6 is skipped (logged) where the
        machine has none - the game then still reaches the server, 0.2 s slower per request."""
        sockets: list[socket.socket] = []
        for host in self.LOOPBACK_HOSTS:
            family = socket.AF_INET6 if ":" in host else socket.AF_INET
            sock = socket.socket(family, socket.SOCK_STREAM)
            try:
                # as uvicorn binds its own (a second server is turned away earlier: setup.port_in_use)
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                if family == socket.AF_INET6:
                    sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
                sock.bind((host, port))
            except OSError as e:
                sock.close()
                if family == socket.AF_INET:
                    for s in sockets:
                        s.close()
                    logger.error(f"Port {port} could not be opened on {host}: {e}. Is Mantella already running?")
                    raise
                logger.warning(f"Not listening on {host} port {port} ({e}): each request from the game waits 0.2 s longer")
                continue
            sockets.append(sock)
        return sockets
