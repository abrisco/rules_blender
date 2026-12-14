// Package blender provides a Gazelle language extension which generates
// `blender_library` targets for `.blend` files.
//
// The files each `.blend` file refers to (other `.blend` files it links to,
// image textures, etc.) are discovered by opening it in Blender.
package blender

import (
	"flag"
	"log"
	"sort"
	"strings"
	"sync"

	"github.com/bazelbuild/bazel-gazelle/config"
	"github.com/bazelbuild/bazel-gazelle/language"
	"github.com/bazelbuild/bazel-gazelle/rule"
)

const (
	// languageName is the name this extension is registered as.
	languageName = "blender"

	// libraryKind is the kind of rule this extension generates.
	libraryKind = "blender_library"

	// rulesBlenderModule is the name of the Bazel module that defines `libraryKind`.
	rulesBlenderModule = "rules_blender"

	// libraryBzl is where `libraryKind` is loaded from within `rulesBlenderModule`.
	libraryBzl = "//blender:blender_library.bzl"
)

type blenderLang struct {
	// inspector reads references from `.blend` files.
	inspector *inspector

	// mu guards everything below.
	mu sync.Mutex

	// packages is the set of directories, relative to the repository root,
	// that are known to be Bazel packages once Gazelle is done.
	packages map[string]bool

	// genFiles maps files that are outputs of rules, relative to the
	// repository root, to the package of the rule.
	genFiles map[string]string

	// libraries locates the `blender_library` of `.blend` files, which are
	// relative to the repository root.
	libraries map[string]libraryRule

	// lfsPointers are `.blend` files, relative to the repository root, whose
	// content has not been downloaded from Git LFS.
	lfsPointers []string
}

var (
	_ language.Language            = (*blenderLang)(nil)
	_ language.FinishableLanguage  = (*blenderLang)(nil)
	_ language.ModuleAwareLanguage = (*blenderLang)(nil)
)

// NewLanguage creates the Gazelle extension for Blender.
func NewLanguage() language.Language {
	return &blenderLang{
		inspector: &inspector{},
		packages:  map[string]bool{},
		genFiles:  map[string]string{},
		libraries: map[string]libraryRule{},
	}
}

func (*blenderLang) Name() string { return languageName }

func (*blenderLang) RegisterFlags(fs *flag.FlagSet, cmd string, c *config.Config) {}

func (*blenderLang) CheckFlags(fs *flag.FlagSet, c *config.Config) error { return nil }

func (*blenderLang) KnownDirectives() []string { return nil }

func (*blenderLang) Configure(c *config.Config, rel string, f *rule.File) {}

func (*blenderLang) Kinds() map[string]rule.KindInfo {
	return map[string]rule.KindInfo{
		libraryKind: {
			MatchAttrs:    []string{"blend_file"},
			NonEmptyAttrs: map[string]bool{"blend_file": true},
			// Rules are removed when a merge leaves no non-empty attributes
			// so `blend_file` must be mergeable for stale rules to be removed.
			MergeableAttrs: map[string]bool{"blend_file": true},
			ResolveAttrs: map[string]bool{
				"data": true,
				"deps": true,
			},
		},
	}
}

func (*blenderLang) Loads() []rule.LoadInfo {
	return loads(rulesBlenderModule)
}

func (*blenderLang) ApparentLoads(moduleToApparentName func(string) string) []rule.LoadInfo {
	name := moduleToApparentName(rulesBlenderModule)
	if name == "" {
		name = rulesBlenderModule
	}
	return loads(name)
}

func loads(repo string) []rule.LoadInfo {
	return []rule.LoadInfo{
		{
			Name:    "@" + repo + libraryBzl,
			Symbols: []string{libraryKind},
		},
	}
}

func (*blenderLang) Fix(c *config.Config, f *rule.File) {}

// DoneGeneratingRules shuts down Blender as no more `.blend` files will be read.
//
// Git LFS pointers are an error since the files `.blend` files refer to are
// unknown without their content, and rules generated without that would be
// wrong. Exiting here means no build files have been written yet.
func (l *blenderLang) DoneGeneratingRules() {
	l.inspector.close()

	l.mu.Lock()
	defer l.mu.Unlock()
	if len(l.lfsPointers) == 0 {
		return
	}

	sort.Strings(l.lfsPointers)
	log.Fatalf(
		"gazelle_blender: the following files are Git LFS pointers. Run `git lfs pull` to download them:\n  %s",
		strings.Join(l.lfsPointers, "\n  "),
	)
}

// addLFSPointer records a `.blend` file whose content has not been downloaded.
func (l *blenderLang) addLFSPointer(file string) {
	l.mu.Lock()
	defer l.mu.Unlock()
	l.lfsPointers = append(l.lfsPointers, file)
}

// addPackage records that a directory is a Bazel package.
func (l *blenderLang) addPackage(rel string) {
	l.mu.Lock()
	defer l.mu.Unlock()
	l.packages[rel] = true
}

// addGenFile records that a file is the output of a rule in a package.
func (l *blenderLang) addGenFile(pkg string, file string) {
	l.mu.Lock()
	defer l.mu.Unlock()
	l.genFiles[file] = pkg
}

// genFilePackage returns the package of the rule a file is an output of.
func (l *blenderLang) genFilePackage(file string) (string, bool) {
	l.mu.Lock()
	defer l.mu.Unlock()
	pkg, ok := l.genFiles[file]
	return pkg, ok
}

// isKnownPackage reports whether a directory was recorded by addPackage.
func (l *blenderLang) isKnownPackage(rel string) bool {
	l.mu.Lock()
	defer l.mu.Unlock()
	return l.packages[rel]
}
