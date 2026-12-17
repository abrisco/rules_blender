// Populate the sidebar
//
// This is a script, and not included directly in the page, to control the total size of the book.
// The TOC contains an entry for each page, so if each page includes a copy of the TOC,
// the total size of the page becomes O(n**2).
class MDBookSidebarScrollbox extends HTMLElement {
    constructor() {
        super();
    }
    connectedCallback() {
        this.innerHTML = '<ol class="chapter"><li class="chapter-item expanded affix "><a href="index.html">Introduction</a></li><li class="chapter-item expanded "><a href="rules.html"><strong aria-hidden="true">1.</strong> rules</a></li><li><ol class="section"><li class="chapter-item expanded "><a href="rules/blender_export.html"><strong aria-hidden="true">1.1.</strong> blender_export</a></li><li class="chapter-item expanded "><a href="rules/blender_library.html"><strong aria-hidden="true">1.2.</strong> blender_library</a></li><li class="chapter-item expanded "><a href="rules/blender_gltf_export.html"><strong aria-hidden="true">1.3.</strong> blender_gltf_export</a></li><li class="chapter-item expanded "><a href="rules/blender_fbx_export.html"><strong aria-hidden="true">1.4.</strong> blender_fbx_export</a></li><li class="chapter-item expanded "><a href="rules/blender_obj_export.html"><strong aria-hidden="true">1.5.</strong> blender_obj_export</a></li><li class="chapter-item expanded "><a href="rules/blender_usd_export.html"><strong aria-hidden="true">1.6.</strong> blender_usd_export</a></li><li class="chapter-item expanded "><a href="rules/blender_render.html"><strong aria-hidden="true">1.7.</strong> blender_render</a></li><li class="chapter-item expanded "><a href="rules/blender_test.html"><strong aria-hidden="true">1.8.</strong> blender_test</a></li><li class="chapter-item expanded "><a href="rules/blender_extension.html"><strong aria-hidden="true">1.9.</strong> blender_extension</a></li><li class="chapter-item expanded "><a href="rules/blender_launcher.html"><strong aria-hidden="true">1.10.</strong> blender_launcher</a></li><li class="chapter-item expanded "><a href="rules/blender_toolchain.html"><strong aria-hidden="true">1.11.</strong> blender_toolchain</a></li></ol></li><li class="chapter-item expanded "><a href="bzlmod.html"><strong aria-hidden="true">2.</strong> bzlmod</a></li></ol>';
        // Set the current, active page, and reveal it if it's hidden
        let current_page = document.location.href.toString().split("#")[0];
        if (current_page.endsWith("/")) {
            current_page += "index.html";
        }
        var links = Array.prototype.slice.call(this.querySelectorAll("a"));
        var l = links.length;
        for (var i = 0; i < l; ++i) {
            var link = links[i];
            var href = link.getAttribute("href");
            if (href && !href.startsWith("#") && !/^(?:[a-z+]+:)?\/\//.test(href)) {
                link.href = path_to_root + href;
            }
            // The "index" page is supposed to alias the first chapter in the book.
            if (link.href === current_page || (i === 0 && path_to_root === "" && current_page.endsWith("/index.html"))) {
                link.classList.add("active");
                var parent = link.parentElement;
                if (parent && parent.classList.contains("chapter-item")) {
                    parent.classList.add("expanded");
                }
                while (parent) {
                    if (parent.tagName === "LI" && parent.previousElementSibling) {
                        if (parent.previousElementSibling.classList.contains("chapter-item")) {
                            parent.previousElementSibling.classList.add("expanded");
                        }
                    }
                    parent = parent.parentElement;
                }
            }
        }
        // Track and set sidebar scroll position
        this.addEventListener('click', function(e) {
            if (e.target.tagName === 'A') {
                sessionStorage.setItem('sidebar-scroll', this.scrollTop);
            }
        }, { passive: true });
        var sidebarScrollTop = sessionStorage.getItem('sidebar-scroll');
        sessionStorage.removeItem('sidebar-scroll');
        if (sidebarScrollTop) {
            // preserve sidebar scroll position when navigating via links within sidebar
            this.scrollTop = sidebarScrollTop;
        } else {
            // scroll sidebar to current active section when navigating via "next/previous chapter" buttons
            var activeSection = document.querySelector('#sidebar .active');
            if (activeSection) {
                activeSection.scrollIntoView({ block: 'center' });
            }
        }
        // Toggle buttons
        var sidebarAnchorToggles = document.querySelectorAll('#sidebar a.toggle');
        function toggleSection(ev) {
            ev.currentTarget.parentElement.classList.toggle('expanded');
        }
        Array.from(sidebarAnchorToggles).forEach(function (el) {
            el.addEventListener('click', toggleSection);
        });
    }
}
window.customElements.define("mdbook-sidebar-scrollbox", MDBookSidebarScrollbox);
