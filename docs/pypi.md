# OpenUI Textual

OpenUI Textual streams [OpenUI Lang](https://github.com/thesysdev/openui/blob/main/spec/language.md) into native Python terminal widgets. Embed the renderer in a Textual app or use the CLI to replay a program or render a live response from an OpenAI-compatible endpoint.

![A service dashboard streams into the terminal and switches from traffic trends to a service table](https://raw.githubusercontent.com/ivarunchaudhary/openui-textual/main/docs/media/dashboard.gif)

## Install and try it

Requires Python 3.10 or later. This is an alpha release.

```sh
python -m pip install --pre openui-textual
openui-textual replay dashboard
```

The bundled `dashboard`, `settings`, and `tickets` demos work offline. Try `openui-textual replay tickets` to filter a ticket queue and submit a form with an in-memory tool provider. Use `openui-textual check dashboard` to validate the dashboard without opening the interface.

The renderer supports streamed widget updates, reactive inputs, and host callbacks for actions and tools. See the [Textual embedding example](https://github.com/ivarunchaudhary/openui-textual/blob/main/examples/tools_demo.py), [offline demo](https://github.com/ivarunchaudhary/openui-textual/blob/main/docs/media/buildathon-demo.mp4), and [fixture guide](https://github.com/ivarunchaudhary/openui-textual/blob/main/docs/fixtures.md).

OpenUI Textual was built for Burn The Chat and is released under the [MIT license](https://github.com/ivarunchaudhary/openui-textual/blob/main/LICENSE).
