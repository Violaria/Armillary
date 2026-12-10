"""Explicit single-candidate chat route used by isolated acceptance Hosts."""


def publishChatRoute(publish, routeId, bindingId, instance, profile):
    def ref(identifier):
        return {'id': identifier, 'revision': 1}

    publish('instancePolicies', {**ref(instance), 'instance': ref(instance), 'enabled': True, 'locality': 'local'})
    publish(
        'policies',
        {
            **ref('fixturePolicy'),
            'maximumLocality': 'local',
            'retry': {'maxAttempts': 1, 'allowFallback': False},
            'maxQueueMs': 1000,
            'maxQueued': 16,
        },
    )
    publish(
        'routes',
        {
            **ref(routeId),
            'enabled': True,
            'aliases': [],
            'strategy': 'priority',
            'policy': ref('fixturePolicy'),
            'requirements': {'capabilities': ['chat'], 'profiles': [profile], 'continuationFormats': []},
            'candidates': [
                {'id': bindingId, 'target': {'kind': 'model', 'reference': ref(bindingId)}, 'priority': 0, 'weight': 1}
            ],
        },
    )
    return ref(routeId)
