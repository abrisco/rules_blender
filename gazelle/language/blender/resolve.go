package blender

import (
	"log"
	"os"
	"path"
	"path/filepath"
	"sort"
	"strings"

	"github.com/bazelbuild/bazel-gazelle/config"
	"github.com/bazelbuild/bazel-gazelle/label"
	"github.com/bazelbuild/bazel-gazelle/repo"
	"github.com/bazelbuild/bazel-gazelle/resolve"
	"github.com/bazelbuild/bazel-gazelle/rule"
)

// Imports indexes each `blender_library` by the path of its `.blend` file so
// other `.blend` files which link to it can find the rule.
func (*blenderLang) Imports(c *config.Config, r *rule.Rule, f *rule.File) []resolve.ImportSpec {
	if r.Kind() != libraryKind {
		return nil
	}

	name, ok := localFile(r.AttrString("blend_file"))
	if !ok {
		return nil
	}

	return []resolve.ImportSpec{
		{
			Lang: languageName,
			Imp:  path.Join(f.Pkg, name),
		},
	}
}

func (*blenderLang) Embeds(r *rule.Rule, from label.Label) []label.Label { return nil }

func (l *blenderLang) Resolve(c *config.Config, ix *resolve.RuleIndex, rc *repo.RemoteCache, r *rule.Rule, imports interface{}, from label.Label) {
	blend, ok := imports.(blendImports)
	if !ok {
		return
	}

	deps := []string{}
	for _, library := range blend.libraries {
		spec := resolve.ImportSpec{Lang: languageName, Imp: library}
		found := false
		for _, result := range ix.FindRulesByImportWithConfig(c, spec, languageName) {
			if result.IsSelfImport(from) {
				continue
			}
			deps = append(deps, result.Label.Rel(from.Repo, from.Pkg).String())
			l.exposeTo(library, from.Pkg)
			found = true
			break
		}
		if !found {
			log.Printf("gazelle_blender: %s: no `%s` was found for linked file: %s. If the file is generated, a `%s` must be written for it by hand.", from, libraryKind, library, libraryKind)
		}
	}

	// Files that do not exist are expected to be generated.
	files := map[string]string{}
	for _, file := range blend.data {
		files[file] = l.findPackage(c, path.Dir(file))
	}
	for _, file := range blend.missing {
		pkg, ok := l.genFilePackage(file)
		if !ok {
			log.Printf("gazelle_blender: %s: refers to a file that does not exist and is not the output of any rule: %s", from, file)
			continue
		}
		files[file] = pkg
	}

	data := []string{}
	for file, pkg := range files {
		name := file
		if pkg != "" {
			name = strings.TrimPrefix(file, pkg+"/")
		}

		// Files in the same package are conventionally referred to by name.
		if pkg == from.Pkg {
			data = append(data, name)
			continue
		}

		data = append(data, label.New("", pkg, name).String())
	}

	setOrDelete(r, "deps", deps)
	setOrDelete(r, "data", data)
}

// setOrDelete sets a sorted list attribute or removes it if there are no values.
func setOrDelete(r *rule.Rule, attr string, values []string) {
	if len(values) == 0 {
		r.DelAttr(attr)
		return
	}
	sort.Strings(values)
	r.SetAttr(attr, values)
}

// findPackage locates the Bazel package a directory is a part of. `dir` is
// slash separated and relative to the repository root.
func (l *blenderLang) findPackage(c *config.Config, dir string) string {
	for {
		if dir == "." {
			dir = ""
		}
		if dir == "" || l.isKnownPackage(dir) || hasBuildFile(c, dir) {
			return dir
		}
		dir = path.Dir(dir)
	}
}

// hasBuildFile reports whether a directory contains a build file.
func hasBuildFile(c *config.Config, dir string) bool {
	for _, name := range c.ValidBuildFileNames {
		info, err := os.Stat(filepath.Join(c.RepoRoot, filepath.FromSlash(dir), name))
		if err == nil && !info.IsDir() {
			return true
		}
	}
	return false
}
