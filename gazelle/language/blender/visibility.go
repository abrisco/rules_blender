package blender

import (
	"log"
	"path"
	"strings"

	"github.com/bazelbuild/bazel-gazelle/rule"
)

const (
	visibilityPublic  = "//visibility:public"
	visibilityPrivate = "//visibility:private"
)

// libraryRule locates the `blender_library` of a `.blend` file.
type libraryRule struct {
	// pkg is the package of the rule.
	pkg string

	// file is the build file of the package as it was before Gazelle ran or
	// nil if there was none.
	file *rule.File

	// gen is the rule that was generated for the `.blend` file or nil if the
	// rule was written by hand.
	gen *rule.Rule
}

// addLibrary records where the `blender_library` of a `.blend` file is.
// `blend` is relative to the repository root.
func (l *blenderLang) addLibrary(blend string, pkg string, file *rule.File, gen *rule.Rule) {
	l.mu.Lock()
	defer l.mu.Unlock()

	library := l.libraries[blend]
	library.pkg = pkg
	library.file = file
	if gen != nil {
		library.gen = gen
	}
	l.libraries[blend] = library
}

// rule returns the rule that will be written to the build file. An existing
// rule is preferred as generated rules are merged into those.
func (library libraryRule) rule(blend string) *rule.Rule {
	if library.file != nil {
		for _, r := range library.file.Rules {
			if r.Kind() != libraryKind {
				continue
			}
			name, ok := localFile(r.AttrString("blend_file"))
			if ok && path.Join(library.pkg, name) == blend {
				return r
			}
		}
	}

	return library.gen
}

// exposeTo ensures the `blender_library` of a `.blend` file is visible to a
// package with a `.blend` file that links to it. Nothing is changed if the
// package can already see the rule, so any visibility a user has chosen is
// kept and rules are never exposed further than they need to be.
func (l *blenderLang) exposeTo(blend string, pkg string) {
	l.mu.Lock()
	library, ok := l.libraries[blend]
	l.mu.Unlock()
	if !ok || library.pkg == pkg {
		return
	}

	r := library.rule(blend)
	if r == nil || r.ShouldKeep() {
		return
	}

	// Rules without `visibility` use the default of the package.
	hasAttr := r.Attr("visibility") != nil
	var current []string
	if hasAttr {
		current = r.AttrStrings("visibility")
		if current == nil {
			log.Printf("gazelle_blender: //%s:%s: `visibility` is not a list of strings so `//%s:__pkg__` could not be added to it.", library.pkg, r.Name(), pkg)
			return
		}
	} else {
		current = defaultVisibility(library.file)
	}

	for _, entry := range current {
		if isVisibleTo(entry, pkg) {
			return
		}
	}

	updated := []string{}
	for _, entry := range current {
		// Private cannot be combined with anything else.
		if entry != visibilityPrivate {
			updated = append(updated, entry)
		}
	}
	updated = append(updated, "//"+pkg+":__pkg__")

	r.SetAttr("visibility", updated)
}

// defaultVisibility returns the `default_visibility` of a package.
func defaultVisibility(file *rule.File) []string {
	if file == nil {
		return nil
	}
	for _, r := range file.Rules {
		if r.Kind() == "package" {
			return r.AttrStrings("default_visibility")
		}
	}
	return nil
}

// isVisibleTo reports whether an entry of a `visibility` attribute grants
// access to a package of the same repository. Entries that are not understood
// (e.g. a `package_group`) are assumed not to.
func isVisibleTo(entry string, pkg string) bool {
	if entry == visibilityPublic {
		return true
	}
	if !strings.HasPrefix(entry, "//") {
		return false
	}

	target, name, found := strings.Cut(strings.TrimPrefix(entry, "//"), ":")
	if !found {
		return false
	}

	switch name {
	case "__pkg__":
		return target == pkg
	case "__subpackages__":
		return target == "" || target == pkg || strings.HasPrefix(pkg, target+"/")
	}

	return false
}
