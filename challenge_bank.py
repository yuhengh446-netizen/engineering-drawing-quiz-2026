"""Knowledge-aligned remediation cards, separate from the shared chapter questions."""
import random


def choice(text, answer, *others):
    return {'text': text, 'answer_text': answer, 'choices': [answer, *others]}


TOPICS = {}


def topic(key, point, tip, *cards):
    TOPICS[key] = {'knowledge_point': point, 'tip': tip, 'cards': list(cards)}


topic('paper', '基本图幅', '基本图幅为 A0、A1、A2、A3、A4。沿长边对折得到小一号图幅，面积减半。',
      choice('把一张 A2 图纸沿长边对折，得到的基本图幅是？', 'A3', 'A1', 'A0', 'A4'),
      choice('一张 A3 图纸的面积相当于几张 A4 图纸？', '2 张', '1 张', '4 张', '8 张'))
topic('scale', '绘图比例', '比例是图形尺寸与实物尺寸之比，尺寸数字始终表示实物的实际大小。',
      choice('零件实际长 60 mm，用 1:2 绘制时，图上长度是多少？', '30 mm', '60 mm', '120 mm', '15 mm'),
      choice('图纸按 2:1 绘制，标注尺寸为 25 mm，零件实际长度是多少？', '25 mm', '50 mm', '12.5 mm', '100 mm'))
topic('thin', '细实线的用途', '尺寸线、尺寸界线和剖面线通常采用细实线，不能用它替代可见轮廓的粗实线。',
      choice('给零件标注长度时，尺寸线应采用哪一种图线？', '细实线', '粗实线', '虚线', '细点画线'),
      choice('剖视图中表示剖切区域的剖面线应采用？', '细实线', '粗实线', '虚线', '波浪线'))
topic('hidden', '不可见轮廓线', '不可见轮廓通常用虚线表示，轴线和对称中心线用细点画线表示。',
      choice('外部看不到的孔壁，在普通视图中通常用什么线表示？', '虚线', '粗实线', '细点画线', '波浪线'),
      choice('图中的短划线连续间隔排列，用于表达什么？', '不可见轮廓', '可见轮廓', '尺寸数字', '剖面区域'))
topic('axis', '轴线与中心线', '轴线和对称中心线通常采用细点画线，端部适当超出轮廓。',
      choice('给圆柱零件画回转轴线，应选用？', '细点画线', '粗实线', '虚线', '尺寸线'),
      choice('对称零件的对称中心线，通常采用哪种线型？', '细点画线', '虚线', '粗实线', '波浪线'))
topic('projection', '正投影', '正投影的投射线彼此平行，并且垂直于投影面。',
      choice('一组互相平行的投射线与投影面垂直，这属于？', '正投影', '中心投影', '透视投影', '任意斜投影'),
      choice('正投影的投射方向与投影面之间的夹角是多少？', '90°', '30°', '45°', '60°'))
topic('threeviews', '三视图对应关系', '主视图与俯视图长对正，主视图与左视图高平齐，俯视图与左视图宽相等。',
      choice('主视图中高度为 36 mm，同一物体左视图的对应高度应为？', '36 mm', '18 mm', '72 mm', '不能对应'),
      choice('俯视图已确定物体宽度，补画左视图时应遵循？', '宽相等', '长相等', '高对正', '宽度任意'))
topic('viewsize', '视图反映的尺寸', '主视图反映长和高，俯视图反映长和宽，左视图反映宽和高。',
      choice('已知主视图与俯视图，可由哪个视图读取零件的宽度？', '俯视图', '只有主视图', '标题栏', '尺寸比例栏'),
      choice('一个物体的左视图主要反映哪两个方向的尺寸？', '宽和高', '长和宽', '长和高', '只反映长度'))
topic('firstangle', '第一角画法', '第一角画法的常用配置中，俯视图在主视图下方，左视图在主视图右方。',
      choice('第一角画法中，主视图右方配置的基本视图是？', '左视图', '右视图', '俯视图', '仰视图'),
      choice('按第一角画法补充俯视图时，应放在主视图的什么位置？', '下方', '上方', '左方', '右方'))
topic('solid', '基本体与形体分析', '空间立体由表面围成。复杂组合体可用叠加、切割等方法分解为基本体分析。',
      choice('读一个带孔支座的形状时，合理的起点是？', '分解为底板、立板和孔等基本结构', '只看尺寸数字', '跳过内部结构', '先猜所有不可见线'),
      choice('一个立体挖去局部材料后形成新结构，可用哪种方法分析？', '切割分析', '改变比例', '删除投影', '更改字体'))
topic('isometric', '正等轴测图', '正等轴测图中三根轴之间的夹角均为 120°，画图时先确定轴线与主要轮廓。',
      choice('正等轴测图中，X 轴与 Y 轴的夹角为？', '120°', '90°', '60°', '45°'),
      choice('准备绘制正等轴测图，首先应确定？', '轴测轴和主要轮廓', '所有尺寸数字', '所有隐藏轮廓', '标题栏字体'))
topic('lineparallel', '投影的实形性与积聚性', '直线平行于某投影面时，其在该面上的投影反映实长；平面垂直某投影面时，投影积聚成直线。',
      choice('一条线段平行于 V 面，其正面投影反映什么？', '线段实长', '一定积聚成点', '任意放大的长度', '一定为零'),
      choice('一个平面垂直于 H 面，它的水平投影具有？', '积聚性', '一定反映实形', '透视缩小', '没有投影'))
topic('cylinder', '圆柱的投影', '圆柱轴线垂直于投影面时，该面上的投影为圆。',
      choice('圆柱轴线垂直 H 面，从上方观察得到的俯视图是？', '圆', '三角形', '椭圆截交线', '一条直线'),
      choice('要使圆柱在正面投影中呈圆形，其轴线应如何放置？', '垂直 V 面', '平行 V 面', '平行 H 面即可', '任意倾斜'))
topic('section', '截交线', '截交线是截平面与立体表面的交线；斜切圆柱且切面不平行轴线时，完整截面通常为椭圆。',
      choice('一个平面切过圆柱，与圆柱表面相交得到的线称为？', '截交线', '尺寸线', '回转轴线', '相贯线'),
      choice('平面垂直圆柱轴线截切，截面形状是？', '圆', '三角形', '抛物线', '矩形'))
topic('sectionshape', '截面实形与可见性', '截面平行于某投影面时，该面上的投影反映截面实形。不可见轮廓使用虚线。',
      choice('截平面平行于 V 面，哪个投影能直接反映截面实形？', '正面投影', '水平投影一定可以', '侧面投影一定可以', '任意投影都相同'),
      choice('补画截切体视图时，对遮挡在内部的轮廓应怎样表达？', '按可见性采用虚线', '全部画粗实线', '全部省略', '全部画点画线'))
topic('hatching', '剖面线', '剖面线表示被剖切材料的区域，常用与主要轮廓或对称线成 45° 的细实线。',
      choice('剖视图中成组排列的细实线用于表示？', '剖切到的材料区域', '物体运动方向', '尺寸测量方向', '不可见轮廓'),
      choice('同一零件在不同剖切区域的剖面线通常应？', '方向和间隔保持一致', '任意改变方向', '都换成虚线', '都画成粗实线'))
topic('dimensions', '尺寸标注', '尺寸标注应正确、完整、清晰。尺寸线、尺寸界线和尺寸数字组成尺寸标注，优先采用合理基准。',
      choice('一处尺寸的数字表示什么？', '零件的实际大小', '图上量取的长度', '图框的宽度', '绘图纸张的比例'),
      choice('标注同一个结构尺寸时，应优先采用？', '统一且合理的尺寸基准', '每次重新选择任意起点', '让尺寸越多越好', '只考虑箭头是否美观'))
topic('dimensionparts', '尺寸标注的组成与要求', '尺寸标注由尺寸线、尺寸界线和尺寸数字等构成，应正确、完整、清晰，避免不必要的重复标注。',
      choice('下列哪一项属于尺寸标注的组成？', '尺寸界线', '零件明细栏', '剖切材料名称', '视图名称'),
      choice('发现同一尺寸在多个位置重复标注，应如何处理？', '检查并保留必要的唯一标注', '继续增加重复标注', '删除全部尺寸', '改用粗实线写数字'))
topic('halfsection', '半剖与局部剖视图', '对称零件可用半剖视图兼顾内外结构。局部剖视的分界通常用波浪线或双折线。',
      choice('对称零件既要表达外形又要表达内部孔腔，常选用？', '半剖视图', '只画不可见虚线', '只画尺寸线', '只画标题栏'),
      choice('局部剖视与未剖部分的分界，通常选用？', '波浪线或双折线', '粗实线', '细点画线', '尺寸界线'))
topic('threads', '螺纹的规定画法', '螺纹采用规定画法表达，大径、小径分别使用规定的粗细图线。',
      choice('外螺纹轴向视图中，螺纹大径轮廓通常用？', '粗实线', '虚线', '波浪线', '尺寸界线'),
      choice('外螺纹的小径轮廓通常采用？', '细实线', '粗实线', '虚线', '细点画线'))
topic('tolerance', '形位公差与表面要求', '形位公差框格表达几何精度要求，表面粗糙度符号标注相应表面的加工质量要求。',
      choice('形位公差框格中的数值通常说明？', '允许的几何误差范围', '图纸的幅面大小', '零件编号', '视图比例'),
      choice('表面粗糙度符号应对应标注在什么位置？', '有该表面要求的轮廓或引出线上', '任意空白处且不指向表面', '只写在页码旁', '只写在尺寸比例后'))
topic('assembly', '装配图识读', '装配图表达零件之间的装配、配合和连接关系，零件序号与明细栏对应。',
      choice('装配图中标出的零件序号，主要用于查找？', '明细栏中的对应零件', '每个尺寸的公差', '图纸的折叠顺序', '绘图线宽'),
      choice('阅读装配图时，要重点理解？', '零件之间的连接和配合关系', '单个字体的笔画', '纸张颜色', '所有零件的绘图比例必须不同'))
topic('assemblysection', '装配图中的剖切表达', '按规定纵向剖切的实心轴和标准紧固件通常不画剖面线，相邻零件用不同方向或间隔区分。',
      choice('沿螺栓轴线纵向剖切装配体时，螺栓通常如何表达？', '按不剖处理', '整件涂黑', '删除螺栓轮廓', '只画虚线'),
      choice('剖视图中相邻两个零件的剖面线，可怎样区分？', '采用不同方向或间隔', '必须完全相同', '全部改为虚线', '删除其中一个零件'))
topic('exploded', '装配分解表达', '分解图有助于说明零部件的组成、相对位置和装配顺序。',
      choice('为了更直观地说明零件的装配先后关系，可采用？', '装配分解图', '只列尺寸数字', '只画一个圆', '改动投影比例'),
      choice('阅读分解图时，应结合什么理解零件位置？', '连接方向和装配关系', '文字颜色', '纸张厚度', '标题栏的边框线宽'))
topic('drawings', '组合体绘图与检查', '补画视图时保持长对正、高平齐、宽相等，逐项检查孔、槽、台阶的可见性和线型。',
      choice('补画左视图之前，应从已知视图提取哪些信息？', '高度、宽度和结构对应关系', '只提取纸张大小', '只提取图框位置', '不需要对应已知视图'),
      choice('完成组合体视图后，检查不可见孔槽时应重点核对？', '结构位置与虚线表达', '所有图线是否都一样粗', '是否删去中心线', '是否任意改变尺寸'))

LEGACY_TOPICS = {
    1:'paper',2:'paper',3:'thin',10:'paper',11:'scale',12:'hidden',13:'thin',14:'axis',46:'scale',
    4:'projection',5:'threeviews',6:'viewsize',15:'projection',16:'firstangle',17:'viewsize',18:'threeviews',19:'firstangle',20:'threeviews',47:'threeviews',
    7:'solid',8:'isometric',9:'isometric',21:'lineparallel',22:'lineparallel',23:'cylinder',24:'isometric',25:'axis',48:'isometric',
    26:'section',27:'section',28:'sectionshape',29:'sectionshape',30:'hatching',
    31:'solid',32:'dimensions',33:'dimensionparts',34:'dimensions',35:'dimensions',49:'dimensionparts',
    36:'halfsection',37:'halfsection',38:'threads',39:'tolerance',40:'tolerance',50:'halfsection',
    41:'assembly',42:'assembly',43:'assembly',44:'assemblysection',45:'exploded',51:'assembly',
}


def concept_cards(question):
    """Use the author's explanation for a new/unique knowledge point, never an unrelated chapter question."""
    point=(question.get('knowledge_point') or '').strip() or '本题解题依据'
    explanation=(question.get('explanation') or '').strip()
    if explanation:
        distractors=['只看一个投影即可忽略其他已知条件。', '图形看起来相似即可，不需要核对投影和结构。', '不需要检查题目给定的几何关系与表达要求。']
        return {'knowledge_point':point,'tip':explanation,'cards':[
            choice(f'巩固“{point}”：下面哪一项符合本题的解题依据？',explanation,*distractors),
            choice(f'应用“{point}”解答同类问题，应该采用哪种判断依据？',explanation,*reversed(distractors))]}
    # New unannotated items still have an answer-based equivalent exercise.
    options=question.get('options') or []
    answer=str(question.get('correct_answer') or '')
    correct='；'.join(options[ord(letter)-65] for letter in answer if 'A'<=letter<=chr(64+len(options))) if options else answer.split('|')[0]
    if not correct:
        return TOPICS['drawings']
    wrong=[value for i,value in enumerate(options) if chr(65+i) not in answer]
    wrong=(wrong+['仅凭外观猜测，不核对已知条件。','忽略题目中的条件。','无需检查表达规范。'])[:3]
    return {'knowledge_point':point,'tip':'结合已知条件和题意核对判断依据，再作答。','cards':[
        choice('同类巩固：'+question['text'],correct,*wrong),
        choice('换一种方式检查本题：应选择哪一项结论？\n'+question['text'],correct,*reversed(wrong))]}


def bank_for(question):
    source=question.get('source_key') or ''
    if source.startswith('legacy:'):
        try:
            key=LEGACY_TOPICS.get(int(source.split(':')[1]))
        except ValueError:
            key=None
        if key:return TOPICS[key]
    if question.get('question_type')=='drawing':return TOPICS['drawings']
    if question.get('chapter_id')==10:return TOPICS['drawings']
    point=question.get('knowledge_point') or ''
    if point=='三视图投影规律':return TOPICS['threeviews']
    if point=='尺寸标注三要素':return TOPICS['dimensionparts']
    if point=='轴测图基础':return TOPICS['isometric']
    if point=='绘图比例':return TOPICS['scale']
    if point=='剖视图表达':return TOPICS['halfsection']
    if point=='装配图识读':return TOPICS['assembly']
    return concept_cards(question)


def make_card(question, attempt, token):
    bank=bank_for(question)
    item=bank['cards'][attempt % len(bank['cards'])]
    options=list(item['choices'])
    random.SystemRandom().shuffle(options)
    return {'token':token,'question_type':'single','text':item['text'],'options':options,
            'correct_answer':chr(65+options.index(item['answer_text'])),
            'knowledge_point':bank['knowledge_point'],'tip':bank['tip']}
