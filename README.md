# 雪夜点灯

一份可用手指擦亮的圣诞贺卡。轻触写着「Dear Xiao Feng,」的冰面，霜纹化开，露出有钟楼、尖塔和积雪屋檐的童话小镇。擦过的地方会露出暖光，涂够 88% 后，整座小镇一起亮起来。

- [打开贺卡](https://zhouhui668.github.io/snowlight-christmas/)
- [听《雪夜圆舞曲》](https://zhouhui668.github.io/snowlight-christmas/lantern-waltz.mp3)，原创 46 秒立体声配乐

## 打开与分享

微信里请使用 HTTPS 网页链接。`index.html` 内嵌画面、字体和脚本，单独打开也可以融冰、擦拭和点亮小镇。配乐 `lantern-waltz.mp3` 放在 HTML 同一目录，第一次轻触冰面后才开始加载。配乐加载期间可以照常操作，也可以在首屏关闭音乐。手机竖拿时页面会自动旋转，保留横屏构图。桌面可以在擦拭时按 Enter 直接观看，也可按 M 切换音乐。

贺卡会随微信内网页的可见区域调整尺寸。微信自己的标题栏和返回工具栏仍由微信显示。如需排查手机手势，在网址后加 `?debug=1` 可看到覆盖率、触摸事件和页面滚动量。

## 重建

童话小镇在 Blender 4.5 中建模并渲染。配乐由 Python 合成。中文标题字来自 [Noto Serif SC](https://github.com/google/fonts/tree/main/ofl/notoserifsc)，按 [SIL OFL 1.1](source/Font-OFL.txt) 随贺卡分发。

以下命令可生成小镇渲染图、配乐和字体，需 Blender 4.5、NumPy、FFmpeg、`cwebp`、FontTools 和 Brotli。

```sh
assets=$(mktemp -d)
blender --background --factory-startup --python-exit-code 1 --python source/render.py -- village "$assets"
for subject in village village-frost; do
  cwebp -quiet -q 90 -m 6 -alpha_q 100 "$assets/$subject.png" -o "$assets/$subject.webp"
done
python3 source/score.py "$assets/score.wav"
ffmpeg -i "$assets/score.wav" -af volume=-2dB -codec:a libmp3lame -q:a 6 "$assets/score.mp3"
curl -fsSL 'https://raw.githubusercontent.com/google/fonts/main/ofl/notoserifsc/NotoSerifSC%5Bwght%5D.ttf' -o "$assets/NotoSerifSC.ttf"
fonttools varLib.instancer "$assets/NotoSerifSC.ttf" wght=800 --output "$assets/NotoSerifSC-800.ttf"
fonttools subset "$assets/NotoSerifSC-800.ttf" --text='雪夜点灯圣诞快乐点亮好接下请你收给的云信喜欢愿一束星光平安温暖冬日雪球送礼物落小镇里' --flavor=woff2 --output-file="$assets/Title.woff2"
```

如果已有完整的素材目录，可以用新生成的文件更新对应素材，再运行 `python3 source/build.py /path/to/assets` 重新打包。更新配乐时，也将生成的 `score.mp3` 复制到项目根目录并命名为 `lantern-waltz.mp3`。

`cover.jpg` 是 1200 × 630 的分享封面。可以用 1200 × 630 的浏览器视口截图更新。启动本机预览可用 `python3 -m http.server 8831 --bind 127.0.0.1`。
