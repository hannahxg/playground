"""Edition-specific browsing positions; source clouds and assemblies stay unchanged."""


def browsing_layout(fragments, edition="dark"):
    if edition == "light" or not fragments:
        return fragments
    heights = [source["position"][1] for source in fragments.values()]
    center = (min(heights) + max(heights)) / 2
    return {key: {**source, "position": [source["position"][0],
            center + (source["position"][1] - center) * 1.5, source["position"][2]]}
            for key, source in fragments.items()}
