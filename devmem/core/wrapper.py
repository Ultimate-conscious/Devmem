"""
PTY Wrapper for DevMem.

Spawns a pseudo-terminal to run commands while capturing all I/O.
This module handles transparent passthrough of ANSI codes and terminal resizing.
"""

from __future__ import annotations

import os
import pty
import select
import signal
import subprocess
import sys
import termios
import tty
from io import BytesIO
from typing import Callable


class PTYWrapper:
    """Wrapper that spawns a PTY and captures all I/O."""

    def __init__(
        self,
        command: str | list[str],
        cwd: str | None = None,
        on_output: Callable[[bytes], None] | None = None,
    ) -> None:
        """
        Initialize the PTY wrapper.

        Args:
            command: The command to run (string or list of args)
            cwd: Working directory for the command
            on_output: Optional callback for each output chunk
        """
        if isinstance(command, str):
            self.command = ["/bin/sh", "-c", command]
        else:
            self.command = command

        self.cwd = cwd or os.getcwd()
        self.on_output = on_output
        self.buffer = BytesIO()
        self.master_fd: int | None = None
        self.child_pid: int | None = None
        self._old_termios: list | None = None

    def run(self) -> tuple[int, bytes]:
        """
        Run the command in a PTY and capture output.

        Returns:
            Tuple of (exit_code, captured_output)
        """
        # Save original terminal settings
        if sys.stdin.isatty():
            self._old_termios = termios.tcgetattr(sys.stdin)

        # Create PTY
        self.child_pid, self.master_fd = pty.fork()

        if self.child_pid == 0:
            # Child process
            self._run_child()
            # Never reached
            return (0, b"")

        # Parent process
        try:
            return self._run_parent()
        finally:
            self._cleanup()

    def _run_child(self) -> None:
        """Execute the command in the child process."""
        os.chdir(self.cwd)
        os.execvp(self.command[0], self.command)

    def _run_parent(self) -> tuple[int, bytes]:
        """Handle parent process I/O loop."""
        assert self.master_fd is not None
        assert self.child_pid is not None

        # Set up raw mode if we're in a terminal
        if sys.stdin.isatty():
            tty.setraw(sys.stdin.fileno())
            self._setup_window_resize()

        # Initial window size sync
        self._sync_window_size()

        exit_code = self._io_loop()

        return (exit_code, self.buffer.getvalue())

    def _io_loop(self) -> int:
        """Main I/O loop - reads from master and stdin, writes to stdout."""
        assert self.master_fd is not None
        assert self.child_pid is not None

        stdin_fd = sys.stdin.fileno()
        fds = [self.master_fd]

        if sys.stdin.isatty():
            fds.append(stdin_fd)

        while True:
            try:
                ready, _, _ = select.select(fds, [], [], 0.1)
            except (select.error, OSError):
                # Interrupted by signal, continue
                continue

            for fd in ready:
                if fd == self.master_fd:
                    # Read from child process
                    try:
                        data = os.read(self.master_fd, 4096)
                    except OSError:
                        # Child process closed
                        data = b""

                    if not data:
                        # Child closed, get exit status
                        _, status = os.waitpid(self.child_pid, 0)
                        return os.waitstatus_to_exitcode(status)

                    # Write to stdout immediately (unbuffered)
                    os.write(sys.stdout.fileno(), data)

                    # Capture to buffer
                    self.buffer.write(data)

                    # Call output callback if provided
                    if self.on_output:
                        self.on_output(data)

                elif fd == stdin_fd:
                    # Read from user input
                    try:
                        data = os.read(stdin_fd, 1024)
                    except OSError:
                        continue

                    if data:
                        # Forward to child process
                        os.write(self.master_fd, data)

            # Check if child has exited
            pid, status = os.waitpid(self.child_pid, os.WNOHANG)
            if pid != 0:
                # Drain any remaining output
                try:
                    while True:
                        ready, _, _ = select.select([self.master_fd], [], [], 0.1)
                        if not ready:
                            break
                        data = os.read(self.master_fd, 4096)
                        if not data:
                            break
                        os.write(sys.stdout.fileno(), data)
                        self.buffer.write(data)
                except OSError:
                    pass
                return os.waitstatus_to_exitcode(status)

    def _setup_window_resize(self) -> None:
        """Set up SIGWINCH handler for terminal resizing."""
        signal.signal(signal.SIGWINCH, self._handle_resize)

    def _handle_resize(self, signum: int, frame: object) -> None:
        """Handle terminal resize signal."""
        self._sync_window_size()

    def _sync_window_size(self) -> None:
        """Sync the PTY window size with the actual terminal."""
        if self.master_fd is None:
            return

        if not sys.stdin.isatty():
            return

        try:
            import fcntl
            import struct

            # Get current terminal size
            packed = fcntl.ioctl(
                sys.stdin.fileno(),
                termios.TIOCGWINSZ,
                struct.pack("HHHH", 0, 0, 0, 0),
            )
            rows, cols, _, _ = struct.unpack("HHHH", packed)

            # Set PTY size
            fcntl.ioctl(
                self.master_fd,
                termios.TIOCSWINSZ,
                struct.pack("HHHH", rows, cols, 0, 0),
            )
        except Exception:
            # Ignore errors - not critical
            pass

    def _cleanup(self) -> None:
        """Clean up resources."""
        # Restore terminal settings
        if self._old_termios is not None and sys.stdin.isatty():
            try:
                termios.tcsetattr(
                    sys.stdin.fileno(),
                    termios.TCSAFLUSH,
                    self._old_termios,
                )
            except Exception:
                pass

        # Close master FD
        if self.master_fd is not None:
            try:
                os.close(self.master_fd)
            except Exception:
                pass


def run_command(
    command: str,
    cwd: str | None = None,
    on_output: Callable[[bytes], None] | None = None,
) -> tuple[int, bytes]:
    """
    Run a command in a PTY and capture its output.

    This is the main entry point for the wrapper functionality.

    Args:
        command: The shell command to run
        cwd: Working directory (defaults to current directory)
        on_output: Optional callback called for each output chunk

    Returns:
        Tuple of (exit_code, full_captured_output)

    Example:
        exit_code, output = run_command("ls -la")
        print(f"Command exited with {exit_code}")
        print(output.decode('utf-8', errors='replace'))
    """
    wrapper = PTYWrapper(command, cwd=cwd, on_output=on_output)
    return wrapper.run()


def run_command_simple(command: str, cwd: str | None = None) -> tuple[int, str]:
    """
    Simplified version that returns decoded string output.

    Args:
        command: The shell command to run
        cwd: Working directory

    Returns:
        Tuple of (exit_code, output_string)
    """
    exit_code, raw_output = run_command(command, cwd=cwd)
    output = raw_output.decode("utf-8", errors="replace")
    return exit_code, output
