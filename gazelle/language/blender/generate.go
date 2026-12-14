package blender

import (
	"bytes"
	"io"
	"log"
	"os"
	"path"
	"path/filepath"
	"regexp"
	"sort"
	"strings"

	"github.com/bazelbuild/bazel-gazelle/language"
	"github.com/bazelbuild/bazel-gazelle/rule"
)

const blendExtension = ".blend"

// lfsPointerPrefix is what a file tracked by Git LFS starts with when its
// content has not been downloaded.
var lfsPointerPrefix = []byte("version https://git-lfs.github.com/spec/")

// invalidNameChars matches anything that should not be part of a target name.
var invalidNameChars = regexp.MustCompile(`[^A-Za-z0-9_.+-]`)

// tileTokens maps the tokens Blender replaces with a tile number to a glob
// that matches the files of each tile.
var tileTokens = map[string]string{
	"<UDIM>":   "[0-9][0-9][0-9][0-9]",
	"<UVTILE>": "u[0-9]*_v[0-9]*",
}

// blendImports is the unresolved form of what a `blender_library` refers to.
// All paths are slash separated and relative to the repository root.
type blendImports struct {
	// libraries are the `.blend` files that are linked directly.
	libraries []string

	// data are all other files (e.g. image textures).
	data []string

	// missing are files that do not exist. These are only valid if they turn
	// out to be the output of some rule.
	missing []string
}

func (l *blenderLang) GenerateRules(args language.GenerateArgs) language.GenerateResult {
	var result language.GenerateResult

	if args.File != nil {
		l.addPackage(args.Rel)
	}

	// All `.blend` files of the package, whether or not rules are generated
	// for them, so rules are only removed when a file no longer exists.
	blendFiles := map[string]bool{}
	for _, name := range args.GenFiles {
		l.addGenFile(args.Rel, path.Join(args.Rel, name))
		if strings.HasSuffix(name, blendExtension) {
			blendFiles[name] = true
		}
	}

	// Rules that already exist, including any written by hand (e.g. for a
	// generated `.blend` file), so their visibility can be updated.
	if args.File != nil {
		for _, r := range args.File.Rules {
			if r.Kind() != libraryKind {
				continue
			}
			if name, ok := localFile(r.AttrString("blend_file")); ok {
				l.addLibrary(path.Join(args.Rel, name), args.Rel, args.File, nil)
			}
		}
	}

	var sources []string
	for _, name := range args.RegularFiles {
		if strings.HasSuffix(name, blendExtension) {
			blendFiles[name] = true
			sources = append(sources, name)
		}
	}
	sort.Strings(sources)

	for _, name := range sources {
		path := filepath.Join(args.Dir, name)
		display := filepath.ToSlash(filepath.Join(args.Rel, name))

		// Reported all at once by `DoneGeneratingRules`.
		if isLFSPointer(path) {
			l.addLFSPointer(display)
			continue
		}

		refs, err := l.inspector.inspect(path)
		if err != nil {
			log.Printf("gazelle_blender: %s: %v", display, err)
			continue
		}

		for _, absolute := range refs.Absolute {
			log.Printf("gazelle_blender: %s: refers to a file by absolute path, which is different on every machine: %s", display, absolute)
		}

		r := rule.NewRule(libraryKind, ruleName(name))
		r.SetAttr("blend_file", name)

		// No `visibility` is set. Packages that link to this file are added
		// by `Resolve` and anything else is for users to decide.
		l.addLibrary(display, args.Rel, args.File, r)

		result.Gen = append(result.Gen, r)
		existing, missing := expandFiles(display, refs.Files)
		result.Imports = append(result.Imports, blendImports{
			libraries: workspacePaths(args.Config.RepoRoot, display, refs.Libraries),
			data:      workspacePaths(args.Config.RepoRoot, display, existing),
			missing:   workspacePaths(args.Config.RepoRoot, display, missing),
		})
	}

	if len(result.Gen) > 0 {
		l.addPackage(args.Rel)
	}

	// Remove rules whose `.blend` file no longer exists.
	if args.File != nil {
		for _, r := range args.File.Rules {
			if r.Kind() != libraryKind {
				continue
			}
			name, ok := localFile(r.AttrString("blend_file"))
			if ok && !blendFiles[name] {
				result.Empty = append(result.Empty, rule.NewRule(libraryKind, r.Name()))
			}
		}
	}

	return result
}

// ruleName derives the name of a rule from the name of a `.blend` file.
func ruleName(file string) string {
	return invalidNameChars.ReplaceAllString(strings.TrimSuffix(file, blendExtension), "_")
}

// localFile extracts a file name from a label if the label refers to a file
// in the same package as the rule it's an attribute of.
func localFile(label string) (string, bool) {
	if label == "" || strings.HasPrefix(label, "@") || strings.HasPrefix(label, "//") {
		return "", false
	}
	return strings.TrimPrefix(label, ":"), true
}

// isLFSPointer reports whether a file is a Git LFS pointer rather than the
// file it's a pointer to.
func isLFSPointer(path string) bool {
	file, err := os.Open(path)
	if err != nil {
		return false
	}
	defer file.Close()

	prefix := make([]byte, len(lfsPointerPrefix))
	if _, err := io.ReadFull(file, prefix); err != nil {
		return false
	}

	return bytes.Equal(prefix, lfsPointerPrefix)
}

// expandFiles converts the files a `.blend` file refers to into files that
// exist and files that do not, which may yet be the output of a rule. `blend`
// identifies the `.blend` file in logs.
func expandFiles(blend string, files []string) ([]string, []string) {
	var expanded []string
	var missing []string
	for _, file := range files {
		pattern := file
		isTiled := false
		for token, glob := range tileTokens {
			if strings.Contains(pattern, token) {
				pattern = strings.ReplaceAll(pattern, token, glob)
				isTiled = true
			}
		}

		if isTiled {
			matches, err := filepath.Glob(pattern)
			if err != nil || len(matches) == 0 {
				log.Printf("gazelle_blender: %s: no files found for tiled image: %s", blend, file)
				continue
			}
			expanded = append(expanded, matches...)
			continue
		}

		info, err := os.Stat(file)
		if err != nil {
			missing = append(missing, file)
			continue
		}
		if info.IsDir() {
			log.Printf("gazelle_blender: %s: refers to a directory, the contents of which must be added to `data` manually: %s", blend, file)
			continue
		}

		expanded = append(expanded, file)
	}

	return expanded, missing
}

// workspacePaths converts absolute paths to sorted, slash separated paths
// that are relative to the repository root. `blend` identifies the `.blend`
// file in logs.
func workspacePaths(repoRoot string, blend string, paths []string) []string {
	relative := []string{}
	for _, path := range paths {
		rel, err := filepath.Rel(repoRoot, path)
		if err != nil || rel == ".." || strings.HasPrefix(rel, ".."+string(filepath.Separator)) || filepath.IsAbs(rel) {
			log.Printf("gazelle_blender: %s: refers to a file outside of the repository: %s", blend, path)
			continue
		}
		relative = append(relative, filepath.ToSlash(rel))
	}
	sort.Strings(relative)

	return relative
}
