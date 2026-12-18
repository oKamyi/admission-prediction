// 图表脚本：全部颜色取自 CSS 变量，静态渲染（animation: false）
(function () {
  var style = getComputedStyle(document.documentElement);
  var accent = style.getPropertyValue('--accent').trim();
  var accent2 = style.getPropertyValue('--accent2').trim();
  var ink = style.getPropertyValue('--ink').trim();
  var muted = style.getPropertyValue('--muted').trim();
  var rule = style.getPropertyValue('--rule').trim();
  var bg2 = style.getPropertyValue('--bg2').trim();

  var baseText = { color: muted, fontSize: 12 };
  var axisLine = { lineStyle: { color: rule } };
  var splitLine = { lineStyle: { color: rule, type: 'dashed' } };

  // ---------- 图 1：warm 分年 MAE ----------
  var warm = echarts.init(document.getElementById('chart-warm'), null, { renderer: 'svg' });
  warm.setOption({
    animation: false,
    color: [accent, accent2, muted],
    tooltip: { trigger: 'axis', appendToBody: true, valueFormatter: function (v) { return Number(v).toLocaleString() + ' 位'; } },
    legend: { data: ['持久化（上年锚点）', '集成 0.35/0.40/0.25', '冷启动模型单独用'], textStyle: baseText, top: 0, itemWidth: 14, itemHeight: 8 },
    grid: { left: 64, right: 24, top: 48, bottom: 40 },
    xAxis: { type: 'category', data: ['2023', '2024', '2025', '2026*'], axisLine: axisLine, axisLabel: baseText, axisTick: { show: false } },
    yAxis: { type: 'value', name: 'MAE（位）', nameTextStyle: baseText, axisLabel: baseText, axisLine: { show: false }, splitLine: splitLine },
    series: [
      { name: '持久化（上年锚点）', type: 'line', data: [8527, 10025, 9021, 6648], symbolSize: 7, lineStyle: { width: 2 },
        label: { show: true, position: 'top', fontSize: 11, color: ink, formatter: function (p) { return p.value.toLocaleString(); } } },
      { name: '集成 0.35/0.40/0.25', type: 'line', data: [8527, 9858, 8897, 7200], symbolSize: 7, lineStyle: { width: 2, type: 'solid' } },
      { name: '冷启动模型单独用', type: 'line', data: [14598, 15554, 15080, 19751], symbolSize: 6, lineStyle: { width: 1.5, type: 'dashed' } }
    ]
  });
  window.addEventListener('resize', function () { warm.resize(); });

  // ---------- 图 2：样本占比 vs 误差贡献 ----------
  var share = echarts.init(document.getElementById('chart-share'), null, { renderer: 'svg' });
  share.setOption({
    animation: false,
    color: [bg2, accent2],
    tooltip: { trigger: 'axis', appendToBody: true, axisPointer: { type: 'shadow' }, valueFormatter: function (v) { return v + '%'; } },
    legend: { data: ['样本行数占比', '绝对误差贡献占比'], textStyle: baseText, top: 0, itemWidth: 14, itemHeight: 8 },
    grid: { left: 56, right: 24, top: 48, bottom: 40 },
    xAxis: { type: 'category', data: ['985', '211', '双一流', '本科'], axisLine: axisLine, axisLabel: baseText, axisTick: { show: false } },
    yAxis: { type: 'value', max: 100, axisLabel: { color: muted, fontSize: 12, formatter: '{value}%' }, axisLine: { show: false }, splitLine: splitLine },
    series: [
      { name: '样本行数占比', type: 'bar', barWidth: '32%', data: [12.7, 26.8, 21.1, 39.4],
        itemStyle: { color: rule }, label: { show: true, position: 'top', fontSize: 11, color: muted, formatter: '{c}%' } },
      { name: '绝对误差贡献占比', type: 'bar', barWidth: '32%', data: [1.8, 8.2, 9.3, 80.7],
        itemStyle: { color: accent2 }, label: { show: true, position: 'top', fontSize: 11, color: accent2, fontFamily: 'GeistMono', formatter: '{c}%' } }
    ]
  });
  window.addEventListener('resize', function () { share.resize(); });

  // ---------- 图 3：候选方案 增益 + 胜率 ----------
  var cand = echarts.init(document.getElementById('chart-cand'), null, { renderer: 'svg' });
  cand.setOption({
    animation: false,
    tooltip: { trigger: 'axis', appendToBody: true, axisPointer: { type: 'shadow' } },
    legend: { data: ['MAE 增益（%，左轴）', '胜出学校数（右轴）'], textStyle: baseText, top: 0, itemWidth: 14, itemHeight: 8 },
    grid: { left: 58, right: 58, top: 48, bottom: 62 },
    xAxis: {
      type: 'category',
      data: ['shrink_k3\n现行', 'pertier_k1\n档内加权', 'size_prior\n规模斜率', 'kernel_size\n规模核', 'year_decay\n年份近权'],
      axisLine: axisLine, axisTick: { show: false },
      axisLabel: { color: muted, fontSize: 11, lineHeight: 15 }
    },
    yAxis: [
      { type: 'value', name: '增益 %', nameTextStyle: baseText, min: 0, max: 6, axisLabel: { color: muted, fontSize: 12, formatter: '{value}%' }, axisLine: { show: false }, splitLine: splitLine },
      { type: 'value', name: '胜出校数', nameTextStyle: baseText, min: 0, max: 34, axisLabel: baseText, axisLine: { show: false }, splitLine: { show: false } }
    ],
    series: [
      {
        name: 'MAE 增益（%，左轴）', type: 'bar', barWidth: '46%',
        data: [
          { value: 4.75, itemStyle: { color: accent } },
          { value: 4.86, itemStyle: { color: rule } },
          { value: 4.83, itemStyle: { color: accent2 } },
          { value: 2.43, itemStyle: { color: rule } },
          { value: 4.26, itemStyle: { color: rule } }
        ],
        label: { show: true, position: 'top', fontSize: 11, color: ink, fontFamily: 'GeistMono', formatter: function (p) { return '+' + p.value.toFixed(2) + '%'; } },
        markArea: {
          silent: true,
          itemStyle: { color: 'rgba(20,80,74,0.07)' },
          data: [[{ yAxis: 2.82 }, { yAxis: 6.91 }]]
        }
      },
      {
        name: '胜出学校数（右轴）', type: 'line', yAxisIndex: 1, data: [24, 24, 24, 20, 21],
        symbolSize: 8, lineStyle: { width: 2, color: accent2 }, itemStyle: { color: accent2 },
        label: { show: true, position: 'bottom', fontSize: 11, color: accent2, fontFamily: 'GeistMono' }
      }
    ]
  });
  window.addEventListener('resize', function () { cand.resize(); });

  // ---------- 图 4：985 逐校 ----------
  var s985 = echarts.init(document.getElementById('chart-985'), null, { renderer: 'svg' });
  s985.setOption({
    animation: false,
    color: [accent, accent2, muted],
    tooltip: { trigger: 'axis', appendToBody: true, axisPointer: { type: 'shadow' }, valueFormatter: function (v) { return Number(v).toLocaleString() + ' 位'; } },
    legend: { data: ['现行 shrink_k3', '规模斜率先验', '规模核加权'], textStyle: baseText, top: 0, itemWidth: 14, itemHeight: 8 },
    grid: { left: 62, right: 40, top: 48, bottom: 52 },
    xAxis: { type: 'category', data: ['S003\n1.5万人', 'S009\n4.8万', 'S004\n5.6万', 'S006\n6.1万', 'S008\n6.4万', 'S005\n7.1万', 'S010\n7.5万'],
      axisLine: axisLine, axisTick: { show: false }, axisLabel: { color: muted, fontSize: 11, lineHeight: 14 } },
    yAxis: { type: 'value', name: 'MAE（位）', nameTextStyle: baseText, axisLabel: baseText, axisLine: { show: false }, splitLine: splitLine },
    series: [
      { name: '现行 shrink_k3', type: 'bar', data: [5579, 4826, 2462, 1769, 6073, 6050, 9200], barGap: '10%' },
      { name: '规模斜率先验', type: 'bar', data: [1484, 4463, 3408, 3174, 4492, 3765, 7036] },
      { name: '规模核加权', type: 'bar', data: [7095, 4346, 4161, 3239, 4459, 4200, 6812] }
    ]
  });
  window.addEventListener('resize', function () { s985.resize(); });
})();
