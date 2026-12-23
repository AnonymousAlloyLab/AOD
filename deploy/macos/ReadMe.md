# AOD for macOS

Drag AOD into Applications. Open AOD to start the local server and open
the Alloy examples in your browser. Choose **Quit AOD** to stop the server.
The app includes Python, Java and the complete study.

[Worked example](https://github.com/AnonymousAlloyLab/AOD/blob/v1.1.0/docs/using-aod.md)
· [Study results](https://github.com/AnonymousAlloyLab/AOD/blob/v1.1.0/docs/recovery.md)

The app is read-only. Keep optional configuration and credentials
outside the bundle. For a custom configuration or port, start the app
from Terminal with

```sh
open -a AOD --args --config "$HOME/.config/aod/settings.json" --port 8792
```

Only sending a request to an AI provider needs a key. Browsing, editing,
answering questions and checking repairs work offline.
