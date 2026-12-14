package blender

import (
	"bufio"
	_ "embed"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"sync"

	"github.com/bazelbuild/rules_go/go/runfiles"
)

// debugEnv is an environment variable which, when set, shows the output of Blender.
const debugEnv = "GAZELLE_BLENDER_DEBUG"

// sentinel prefixes the lines Blender writes to stdout that are responses.
// This must match `SENTINEL` in `refs_server.py`.
const sentinel = "@@gazelle_blender@@"

//go:embed refs_server.py
var refsServerScript []byte

// blendRefs describes the files a `.blend` file refers to. All paths are absolute.
type blendRefs struct {
	// Libraries are the `.blend` files that are linked directly.
	Libraries []string `json:"libraries"`

	// Files are all other files (e.g. image textures).
	Files []string `json:"files"`

	// Absolute are any references stored in the `.blend` file as an absolute path.
	Absolute []string `json:"absolute"`

	// Error is set if the `.blend` file could not be read.
	Error string `json:"error"`
}

// inspector reads references from `.blend` files using a Blender process that's
// started on first use and shared by all requests.
type inspector struct {
	mu sync.Mutex

	started bool
	err     error

	cmd    *exec.Cmd
	stdin  io.WriteCloser
	stdout *bufio.Reader
	tmpDir string
}

// inspect reads the references of the `.blend` file at an absolute path.
func (i *inspector) inspect(path string) (*blendRefs, error) {
	i.mu.Lock()
	defer i.mu.Unlock()

	if !i.started {
		i.started = true
		i.err = i.start()
	}
	if i.err != nil {
		return nil, i.err
	}

	request, err := json.Marshal(map[string]string{"path": path})
	if err != nil {
		return nil, err
	}
	if _, err := i.stdin.Write(append(request, '\n')); err != nil {
		i.err = fmt.Errorf("failed to communicate with Blender (set %s=1 for details): %w", debugEnv, err)
		return nil, i.err
	}

	for {
		line, err := i.stdout.ReadString('\n')
		if response, ok := strings.CutPrefix(strings.TrimSpace(line), sentinel); ok {
			var refs blendRefs
			if err := json.Unmarshal([]byte(response), &refs); err != nil {
				return nil, fmt.Errorf("unexpected response from Blender: %w", err)
			}
			if refs.Error != "" {
				return nil, errors.New(refs.Error)
			}
			return &refs, nil
		}

		if os.Getenv(debugEnv) != "" && line != "" {
			fmt.Fprint(os.Stderr, line)
		}

		if err != nil {
			i.err = fmt.Errorf("Blender exited unexpectedly (set %s=1 for details): %w", debugEnv, err)
			return nil, i.err
		}
	}
}

// start launches Blender.
func (i *inspector) start() error {
	blender, err := runfiles.Rlocation(blenderRlocationPath)
	if err != nil {
		return fmt.Errorf("failed to locate Blender in runfiles: %w", err)
	}

	i.tmpDir, err = os.MkdirTemp("", "gazelle_blender-")
	if err != nil {
		return err
	}

	script := filepath.Join(i.tmpDir, "refs_server.py")
	if err := os.WriteFile(script, refsServerScript, 0o600); err != nil {
		return err
	}

	i.cmd = exec.Command(
		blender,
		"--background",
		// Ignore any preferences, startup file or add-ons a user has installed.
		"--factory-startup",
		// Never run scripts embedded in the `.blend` files being read.
		"--disable-autoexec",
		"--python-exit-code", "1",
		"--python", script,
	)

	// Blender otherwise loads scripts, extensions and config from a directory
	// in the home of the user running Gazelle.
	userDir := filepath.Join(i.tmpDir, "user")
	i.cmd.Env = append(
		os.Environ(),
		"BLENDER_USER_RESOURCES="+userDir,
		"BLENDER_USER_CONFIG="+filepath.Join(userDir, "config"),
		"BLENDER_USER_DATAFILES="+filepath.Join(userDir, "datafiles"),
		"BLENDER_USER_EXTENSIONS="+filepath.Join(userDir, "extensions"),
		"BLENDER_USER_SCRIPTS="+filepath.Join(userDir, "scripts"),
	)

	if os.Getenv(debugEnv) != "" {
		i.cmd.Stderr = os.Stderr
	}

	if i.stdin, err = i.cmd.StdinPipe(); err != nil {
		return err
	}
	stdout, err := i.cmd.StdoutPipe()
	if err != nil {
		return err
	}
	i.stdout = bufio.NewReader(stdout)

	if err := i.cmd.Start(); err != nil {
		return fmt.Errorf("failed to start Blender: %w", err)
	}

	return nil
}

// close shuts down Blender if it was started.
func (i *inspector) close() {
	i.mu.Lock()
	defer i.mu.Unlock()

	if i.cmd != nil && i.cmd.Process != nil {
		// The server exits once there's nothing left to read.
		i.stdin.Close()
		io.Copy(io.Discard, i.stdout)
		i.cmd.Wait()
		i.cmd = nil
	}

	if i.tmpDir != "" {
		os.RemoveAll(i.tmpDir)
		i.tmpDir = ""
	}

	i.err = errors.New("Blender has been shut down")
}
