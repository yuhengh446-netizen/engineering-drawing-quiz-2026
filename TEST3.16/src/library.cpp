#include <opencv2/opencv.hpp>
#include "opencv2/xfeatures2d.hpp"
#include <iostream>
#include <string>
#include <vector>
#include "library.hpp"
#include <windows.h>

using namespace cv;
using namespace cv::xfeatures2d;
using namespace std;

string ReadIniString(const string &file, const string &section, const string &key, const string &defaultValue)
{
    char buffer[256];
    GetPrivateProfileStringA(section.c_str(), key.c_str(), defaultValue.c_str(), buffer, sizeof(buffer), file.c_str());
    return string(buffer);
}
void WriteIniString(const string &file, const string &section, const string &key, const string &value)
{
    WritePrivateProfileStringA(section.c_str(), key.c_str(), value.c_str(), file.c_str());
}
/**
 * @brief 将多张图像按指定比例堆叠在一起
 * @param imgArray 二维图像数组
 * @param scale 缩放比例
 * @return 堆叠后的图像
 */
Mat stackImages(vector<vector<Mat>> imgArray, float scale)
{
    size_t rows = imgArray.size();
    size_t cols = imgArray[0].size();
    int width = imgArray[0][0].cols;
    int height = imgArray[0][0].rows;

    vector<Mat> rowImages;
    for (size_t i = 0; i < rows; ++i)
    {
        vector<Mat> row;
        for (size_t j = 0; j < cols; ++j)
        {
            Mat resized;
            if (imgArray[i][j].channels() == 1)
                cvtColor(imgArray[i][j], resized, COLOR_GRAY2BGR);
            else
                resized = imgArray[i][j];
            resize(resized, resized, Size(), scale, scale);
            row.push_back(resized);
        }
        Mat rowConcat;
        hconcat(row, rowConcat);
        rowImages.push_back(rowConcat);
    }

    Mat result;
    vconcat(rowImages, result);
    return result;
}
/**
 * @brief 图像预处理：灰度化、高斯模糊、Canny边缘检测、膨胀
 * @param example 输入图像处理对象
 * @param threshold1 Canny边缘检测的第一个阈值
 * @param threshold2 Canny边缘检测的第二个阈值
 */
void preprocessImage(imgprocess &example, int threshold1, int threshold2)
{
    cvtColor(example.Ori, example.Gray, COLOR_BGR2GRAY);
    GaussianBlur(example.Gray, example.Blur, Size(3, 3), 3, 0);
    Canny(example.Blur, example.Canny, 500, 100);
    Mat kernel = getStructuringElement(MORPH_RECT, Size(3, 3));
    dilate(example.Canny, example.Dil, kernel);
}
/**
 * @brief 找出图像中的轮廓并返回四个角点
 * @param example 输入图像处理对象
 * @return 四个角点的坐标
 */
vector<Point> getcountours(imgprocess &example)
{
    vector<vector<Point>> contours;
    vector<Vec4i> hierarchy;
    findContours(example.Dil, contours, hierarchy, RETR_EXTERNAL, CHAIN_APPROX_SIMPLE); //找出形状轮廓

    int Max_area = 0;
    int Max_area_index;
    Mat ROI;
    vector<Point> Corners;                          //角点
    vector<vector<Point>> conPoly(contours.size()); //多边形
    for (int i = 0; i < contours.size(); i++)       //将轮廓循环一遍
    {
        int area = contourArea(contours[i]); //计算轮廓面积

        float peri = arcLength(contours[i], true);
        approxPolyDP(contours[i], conPoly[i], 0.02 * peri, true); //用多边形近似轮廓
        if (area > Max_area && conPoly[i].size() == 4)
        {
            //drawContours(example.Ori, conPoly, i, Scalar(255, 0, 255), 2); //绘制多边形的形状轮廓
            Corners = {conPoly[i][0], conPoly[i][1], conPoly[i][2], conPoly[i][3]};
            Max_area = area;
            Max_area_index = i; //记录最大面积的轮廓索引
        }
    }
    return Corners;
}
/**
 * @brief 在图像上绘制角点和编号
 * @param example 输入图像处理对象
 * @param Corners 角点坐标
 * @note 该函数直接在example.Ori图像上绘制角点和编号，便于观察角点是否正确识别
 */
void Draw_Point(imgprocess &example, vector<Point> Corners)
{
    for (int i = 0; i < Corners.size(); i++)
    {
        circle(example.Ori, Corners[i], 10, Scalar(0, 0, 255), FILLED);
        putText(example.Ori, to_string(i), Corners[i], FONT_HERSHEY_PLAIN, 4, Scalar(255, 0, 0), 4);
    }
}
/**
 * @brief 将四个角点按左上、右上、右下、左下(顺时针)顺序重新排列
 * @param Corners 输入的四个角点
 * @return 重新排列后的四个角点
 */
vector<Point> reorder(vector<Point> Corners)
{
    vector<Point> newPoints;
    vector<int> sumPoints, subPoints;
    for (int i = 0; i < Corners.size(); i++)
    {
        sumPoints.push_back(Corners[i].x + Corners[i].y);
        subPoints.push_back(Corners[i].x - Corners[i].y);
    }
    newPoints.push_back(Corners[min_element(sumPoints.begin(), sumPoints.end()) - sumPoints.begin()]); //0左上
    newPoints.push_back(Corners[max_element(subPoints.begin(), subPoints.end()) - subPoints.begin()]); //1右上
    newPoints.push_back(Corners[max_element(sumPoints.begin(), sumPoints.end()) - sumPoints.begin()]); //2右下
    newPoints.push_back(Corners[min_element(subPoints.begin(), subPoints.end()) - subPoints.begin()]); //3左下

    return newPoints;
}
/**
 * @brief 对图像进行透视变换
 * @param example 输入图像处理对象
 * @param NewCorners 重新排列后的四个角点
 * @param w 透视变换后图像的宽度
 * @param h 透视变换后图像的高度
 * @note 透视变换后图像存储在example.Warp中
 */
void getwarp(imgprocess &example, vector<Point> NewCorners, int Topic_num, float w, float h)
{
    Mat matrix;

    Point2f src[4] = {NewCorners[0], NewCorners[1], NewCorners[2], NewCorners[3]}; //原始图像四角坐标
    //当Topic_num为4或2时，src已经正确赋值，无需修改
    switch (Topic_num)
    {
    case 2:
    case 4:
    {
        Point2f dst[4] = {{0.0f, 0.0f}, {w, 0.0f}, {w, h}, {0.0f, h}};   //变换后坐标
        matrix = getPerspectiveTransform(src, dst);                      //透视变换矩阵
        warpPerspective(example.Ori, example.Warp, matrix, Point(w, h)); //进行透视变化，Warp为变化后的图像
        // src已经正确赋值，无需修改
        break;
    }
    case 3:
    {
        Point2f dst[4] = {{h, 0.0f}, {h, w}, {0.0f, w}, {0.0f, 0.0f}};   //变换后坐标
        matrix = getPerspectiveTransform(src, dst);                      //透视变换矩阵
        warpPerspective(example.Ori, example.Warp, matrix, Point(h, w)); //进行透视变化，Warp为变化后的图像
        break;
    }
    }
}
/**
 * @brief 在图像中画出位于四个角的中点和图像中线，便于观察图像分割情况
 * @param img 输入图像
 * @note 该函数直接在输入图像上绘制线条
 */
void Draw_Mid_line(Mat &img)
{
    Point2f dst[4] = {{0.0f, 0.0f}, {(float)img.cols, 0.0f}, {(float)img.cols, (float)img.rows}, {0.0f, (float)img.rows}};
    Point2f first_point, next_point, mid_point1, mid_point2, mid_point3, mid_point4;
    for (int i = 1; i < 4; i++)
    {
        if (i == 3)
        {
            next_point = dst[i - 3];
        }
        else
        {
            next_point = dst[i + 1];
        }
        first_point = dst[i];
        line(img, first_point, next_point, Scalar(255), 5);
    }
    mid_point1 = {(float)img.cols / 2 - 5, 0.0f};
    mid_point2 = {(float)img.cols / 2 - 5, (float)img.rows};
    mid_point3 = {0.0f, (float)img.rows / 2};
    mid_point4 = {(float)img.cols, (float)img.rows / 2};
    line(img, mid_point1, mid_point2, Scalar(255), 5);
    line(img, mid_point3, mid_point4, Scalar(255), 5);
}
/**
 * @brief 分割模板小题图像，直接从中间分割，提高效率
 * @param formwork 输入模板图像处理对象
 * @param imgWhole_formwork 输出模板所有小题图像对象
 * @param topic_num 小题数量，2或4
 * @note 分割后的小题图像存储在imgWhole_formwork.small_Image中
 */
void Divide_Formwork(imgprocess &formwork, WholeImage &imgWhole_formwork, int topic_num) //模板比较标准，分割小题图像直接从中间分割，提高效率
{
    Point2f cut_point = {0, 80}; //这个点是题目栏的左下角点，目的是为了切掉题目栏，只保留题目图像部分
    Rect2f roi(cut_point.x + 10, cut_point.y + 10, formwork.Warp.cols - cut_point.x - 20, formwork.Warp.rows - cut_point.y - 20);
    formwork.Topic_All = formwork.Warp(roi);
    // namedWindow("Formwork Topic_All", WINDOW_NORMAL | WINDOW_KEEPRATIO);
    // imshow("Formwork Topic_All", formwork.Topic_All); //显示模板的题目区域
    // waitKey(0); //等待按键
    Mat result = formwork.Topic_All.clone();
    int gap; //间隔距离
    gap = 5; //小题如果不空间隔的话，部分小题图像会出现分隔的黑色框线

    if (topic_num == 4)
    {
        //四个题目区域的左上角点和右下角点
        Point topLeft1 = {0, 0};
        Point bottomRight1 = {result.cols / 2 - gap, result.rows / 2 - gap};
        Point topLeft2 = {result.cols / 2 + gap, 0};
        Point bottomRight2 = {result.cols, result.rows / 2 - gap};
        Point topLeft3 = {0, result.rows / 2 + gap};
        Point bottomRight3 = {result.cols / 2 - gap, result.rows};
        Point topLeft4 = {result.cols / 2 + gap, result.rows / 2 + gap};
        Point bottomRight4 = {result.cols, result.rows};
        //四个题目的区域
        vector<Rect2i> rects;
        rects.push_back(Rect2i(topLeft1, bottomRight1));
        rects.push_back(Rect2i(topLeft2, bottomRight2));
        rects.push_back(Rect2i(topLeft3, bottomRight3));
        rects.push_back(Rect2i(topLeft4, bottomRight4));
        for (int i = 0; i < rects.size(); i++)
        {
            Topic sub;
            sub.originalImage = formwork.Topic_All(rects[i]); // 按区域裁剪出每题图像
            imgWhole_formwork.small_Image.push_back(sub);     // 使用 push_back 添加
        }
    }
    if (topic_num == 2)
    {
        //两个题目区域的左上角点
        Point topLeft1 = {0, 0};
        Point bottomRight1 = {result.cols / 2 - gap, result.rows};
        Point topLeft2 = {result.cols / 2 + gap, 0};
        Point bottomRight2 = {result.cols, result.rows};
        //两个题目的区域
        vector<Rect2i> rects;
        rects.push_back(Rect2i(topLeft1, bottomRight1));
        rects.push_back(Rect2i(topLeft2, bottomRight2));
        for (int i = 0; i < rects.size(); i++)
        {
            Topic sub;
            sub.originalImage = formwork.Topic_All(rects[i]); // 按区域裁剪出每题图像
            imgWhole_formwork.small_Image.push_back(sub);     // 使用 push_back 添加
        }
    }
}
/**
 * @brief 计算两条直线的交点
 * @param p1 直线1的起点
 * @param p2 直线1的终点
 * @param p3 直线2的起点
 * @param p4 直线2的终点
 * @return 交点坐标
 */
Point findIntersection(const Point &p1, const Point &p2, const Point &p3, const Point &p4)
{
    // 计算直线的系数
    double A1 = p2.y - p1.y;
    double B1 = p1.x - p2.x;
    double C1 = p2.x * p1.y - p1.x * p2.y;

    double A2 = p4.y - p3.y;
    double B2 = p3.x - p4.x;
    double C2 = p4.x * p3.y - p3.x * p4.y;

    // 计算交点
    double det = A1 * B2 - A2 * B1;
    double x = (B1 * C2 - B2 * C1) / det;
    double y = (C1 * A2 - C2 * A1) / det;

    return Point(x, y);
}
/**
 * @brief 分割样本小题图像，使用霍夫直线检测找到十字框线进行分割
 * @param example 输入样本图像处理对象
 * @param imgWhole 输出样本所有小题图像对象
 * @param topic_num 小题数量，2或4
 * @note 分割后的小题图像存储在imgWhole.small_Image中
 */
void Divide(imgprocess &example, WholeImage &imgWhole, int topic_num)
{
    Point2f cut_point = {0, 80}; //这个点是题目栏的左下角点，目的是为了切掉题目栏，只保留题目图像部分
    Rect2f roi(cut_point.x + 10, cut_point.y + 10, example.Warp.cols - cut_point.x - 20, example.Warp.rows - cut_point.y - 20);
    example.Topic_All = example.Warp(roi);

    Mat imgTopic_All_Gray, imgTopic_All_Binary, imgTopic_All_Dilate;
    cvtColor(example.Topic_All, imgTopic_All_Gray, COLOR_BGR2GRAY);
    threshold(imgTopic_All_Gray, imgTopic_All_Binary, 200, 255, THRESH_BINARY_INV);
    Mat kernel = getStructuringElement(MORPH_RECT, Size(3, 3));
    dilate(imgTopic_All_Binary, imgTopic_All_Dilate, kernel);

    vector<Vec4i> Lines;
    HoughLinesP(imgTopic_All_Dilate, Lines, 1, CV_PI / 180, 100, 100, 10); //检测直线
    Mat result = example.Topic_All.clone();
    //复制一下是方便后面写result.rows和result.cols，要不后面打太长了。还有就是测试的时候可以在result上画出图中的十字框线或者某些点来检测程序是否正确，这样不会破坏example.Topic_All
    Vec4i maxHLine, maxVLine;
    double max_dx = 0, max_dy = 0;
    if (topic_num == 4)
    {
        // 如果是四个题目，则需要找到水平和垂直的最长直线，就是找到图像中的十字框线
        for (const auto &l : Lines)
        {
            double dx = abs(l[2] - l[0]);
            double dy = abs(l[3] - l[1]);

            if (dy > max_dy && dx < 10)
            {
                max_dy = dy;
                maxVLine = l;
            }
            else if (dx > max_dx && dy < 10)
            {
                max_dx = dx;
                maxHLine = l;
            }
        }
        //Point(maxHLine[0], maxHLine[1])是水平直线的左端点，Point(maxHLine[2], maxHLine[3])是水平直线的右端点
        //Point(maxVLine[0], maxVLine[1])是垂直直线的下端点，Point(maxVLine[2], maxVLine[3])是垂直直线的上端点
        // 在图像上画出找到的十字框线
        // line(result, Point(maxHLine[0], maxHLine[1]), Point(maxHLine[2], maxHLine[3]), Scalar(0, 255, 0), 2);
        // line(result, Point(maxVLine[0], maxVLine[1]), Point(maxVLine[2], maxVLine[3]), Scalar(0, 255, 0), 2);
        // imshow("Detected Lines", result); // 显示检测到的直线
        // waitKey(0); // 等待按键
        // 算出十字框线的交点，方便后面划分区域
        Point intersection;
        intersection = findIntersection(
            Point(maxHLine[0], maxHLine[1]),
            Point(maxHLine[2], maxHLine[3]),
            Point(maxVLine[0], maxVLine[1]),
            Point(maxVLine[2], maxVLine[3]));
        //四个题目区域的左上角点和右下角点
        Point topLeft1 = {0, 0};
        Point bottomRight1 = {intersection.x - 5, intersection.y - 5};
        Point topLeft2 = {maxVLine[2] + 5, maxVLine[3]};
        Point bottomRight2 = {result.cols, intersection.y - 5};
        Point topLeft3 = {maxHLine[0], maxHLine[1] + 5};
        Point bottomRight3 = {intersection.x - 5, result.rows};
        Point topLeft4 = {intersection.x + 5, intersection.y + 5};
        Point bottomRight4 = {result.cols, result.rows};
        //四个题目的区域
        vector<Rect2i> rects;
        rects.push_back(Rect2i(topLeft1, bottomRight1));
        rects.push_back(Rect2i(topLeft2, bottomRight2));
        rects.push_back(Rect2i(topLeft3, bottomRight3));
        rects.push_back(Rect2i(topLeft4, bottomRight4));
        for (int i = 0; i < rects.size(); i++)
        {
            Topic sub;
            sub.originalImage = example.Topic_All(rects[i]); // 按区域裁剪出每题图像
            imgWhole.small_Image.push_back(sub);             // 使用 push_back 添加
        }
        // imgWhole.small_Image[0].originalImage = example.Topic_All(rects[0]); //第一题
        // imgWhole.small_Image[1].originalImage = example.Topic_All(rects[1]); //第二题
        // imgWhole.small_Image[2].originalImage = example.Topic_All(rects[2]); //第三题
        // imgWhole.small_Image[3].originalImage = example.Topic_All(rects[3]); //第四题
    }
    if (topic_num == 2)
    {
        // 如果是两个题目，则只需要找到竖直的最长直线
        for (const auto &l : Lines)
        {
            double dx = abs(l[2] - l[0]);
            double dy = abs(l[3] - l[1]);

            if (dy > max_dy && dx < 10)
            {
                max_dy = dy;
                maxVLine = l;
            }
        }
        //两个题目区域的左上角点
        Point topLeft1 = {0, 0};
        Point bottomRight1 = {maxVLine[0] - 5, result.rows};
        Point topLeft2 = {maxVLine[2] + 5, 0};
        Point bottomRight2 = {result.cols, result.rows};
        //两个题目的区域
        vector<Rect2i> rects;
        rects.push_back(Rect2i(topLeft1, bottomRight1));
        rects.push_back(Rect2i(topLeft2, bottomRight2));
        for (int i = 0; i < rects.size(); i++)
        {
            Topic sub;
            sub.originalImage = example.Topic_All(rects[i]); // 按区域裁剪出每题图像
            imgWhole.small_Image.push_back(sub);             // 使用 push_back 添加
        }
    }
}
/**
 * @brief 分类小题图像的视图，区分主视图、左视图、俯视图和立体视图（如果有）
 * @param imgWhole 输入输出小题图像对象
 * @param small_Image_idx 小题图像的索引
 * @param view_num 视图数量，3表示没有立体图，4表示有立体图
 * @param flag1 输出主视图的右下角坐标
 * @param flag2 输出左视图的左上角坐标
 * @note 该函数通过图像处理和几何关系确定各视图的位置，并将结果存储在flag1和flag2中
 * 各个视图存储在imgWhole.small_Image[small_Image_idx]的Main、Left、Top成员中
 */
void Classify_Views(WholeImage &imgWhole, int small_Image_idx, int view_num, vector<Point> &flag1, vector<Point> &flag2)
//view_num为3或4，表示小题图像的视图数量，3表示没有立体图，4表示有立体图,formwork_sample为0表示处理模板，为1表示处理样本
{
    Mat gray, binary;
    Mat kernel = getStructuringElement(MORPH_RECT, Size(3, 3));
    Mat kernel_1 = getStructuringElement(MORPH_RECT, Size(11, 11));
    cvtColor(imgWhole.small_Image[small_Image_idx].originalImage, gray, COLOR_BGR2GRAY);

    threshold(gray, binary, 0, 255, THRESH_BINARY_INV | THRESH_OTSU);
    morphologyEx(binary, binary, MORPH_OPEN, kernel);
    morphologyEx(binary, binary, MORPH_CLOSE, kernel_1);

    // 3. 查找轮廓
    vector<vector<Point>> contours;
    findContours(binary, contours, RETR_EXTERNAL, CHAIN_APPROX_SIMPLE);

    // 4. 保留最大的3个或4个轮廓
    sort(contours.begin(), contours.end(), [](const vector<Point> &a, const vector<Point> &b)
         { return contourArea(a) > contourArea(b); });
    int count = min(view_num, (int)contours.size());

    // 5. 保存所有矩形框
    vector<Rect> rects;
    for (int i = 0; i < count; i++)
    {
        Rect rect = boundingRect(contours[i]);
        rects.push_back(rect);
    }

    // 6. 获取图像右下角坐标
    Mat TEMP = imgWhole.small_Image[small_Image_idx].originalImage.clone();
    Point bottomright(TEMP.cols, TEMP.rows);

    // 7. 如果是有4个视图，找出哪个矩形左上角最接近右下角，该矩形就是立体视图，获取该立体视图矩形的索引
    int skipIndex = -1; // 用于跳过立体视图的索引
    if (rects.size() == 4)
    {
        double minDistance = norm(bottomright - rects[0].tl()); // 初始化最小距离为第一个矩形(rects[0])的左上角到右下角的距离
        skipIndex = 0;                                          //初始化最小距离minDistance是rects[0]的左上角到右下角的距离，所以索引值初始化也为0
        for (int i = 1; i < rects.size(); i++)                  //因为初始化最小距离是从rects[0]开始的，所以循环从1开始
        {
            double distance = norm(bottomright - rects[i].tl());
            if (distance < minDistance)
            {
                minDistance = distance;
                skipIndex = i; // 记录立体图的索引
            }
        }
    }

    // 8. 收集3个视图的左上角坐标和有效的矩形索引
    vector<Point> topleft;    // 用于存储3个视图的左上角坐标
    vector<int> validIndices; // 用于存储有效的矩形索引

    for (int i = 0; i < rects.size(); i++)
    {
        if (i == skipIndex)
            continue; // 如果有4个视图，跳过立体图索引；如果有3个视图，skipIndex=-1，不会跳过任何索引
        topleft.push_back(rects[i].tl());
        validIndices.push_back(i); // 记录有效的矩形索引，无论是3个还是4个视图，validIndices.size()都为3
    }

    // 9. 计算类似 reorder 的几何值
    vector<int> sum, sub;
    for (const auto &pt : topleft)
    {
        sum.push_back(pt.x + pt.y);
        sub.push_back(pt.x - pt.y);
    }

    // 10. 找出对应视图角色
    int idx_main = min_element(sum.begin(), sum.end()) - sum.begin(); // 最靠近左上角，主视图
    int idx_left = max_element(sub.begin(), sub.end()) - sub.begin(); // 最靠近右上角，左视图
    int idx_top = min_element(sub.begin(), sub.end()) - sub.begin();  // 最靠近左下角，俯视图

    // 11. 重新分配
    for (int i = 0; i < validIndices.size(); i++) //无论是3个还是4个视图，validIndices.size()都为3
    {
        int idx = validIndices[i]; // 获取有效矩形的索引
        if (i == idx_main)
        {
            imgWhole.small_Image[small_Image_idx].Main = TEMP(rects[idx]);
            flag1.push_back(rects[idx].br()); // 保存主视图的右下角坐标
            // circle(imgWhole.small_Image[small_Image_idx].originalImage, rects[idx].br(), 5, Scalar(0, 0, 255), -1); // 在主视图的右下角画一个红色圆点
            // imshow("originalImage", imgWhole.small_Image[small_Image_idx].originalImage);
            // waitKey(0); // 等待按键
        }
        else if (i == idx_left)
        {
            imgWhole.small_Image[small_Image_idx].Left = TEMP(rects[idx]);
            flag2.push_back(rects[idx].tl()); // 保存左视图的左上角坐标
        }
        else if (i == idx_top)
        {
            imgWhole.small_Image[small_Image_idx].Top = TEMP(rects[idx]);
        }
    }
    // }
}
/**
 * @brief 使用模板匹配从图像中裁剪出与模板最相似的区域
 * @param img 输入图像
 * @param temp 模板图像
 * @param mode 裁剪模式，0表示裁剪时扩大边界3个像素，1表示不扩大
 * @return 裁剪后的图像
 * @note 如果匹配结果的相似度低于0.18，函数会输出警告信息
 */
Mat Match_cut(const Mat img, const Mat temp, int mode)
{
    if (img.size().width < temp.size().width || img.size().height < temp.size().height)
    {
        cout << "模板尺寸大于图像尺寸，无法匹配" << endl;
        return img;
    }
    Mat result;
    matchTemplate(img, temp, result, TM_CCOEFF_NORMED);
    double minVal, maxVal;
    Point minLoc, maxLoc;
    minMaxLoc(result, &minVal, &maxVal, &minLoc, &maxLoc);
    Rect rect;
    if (!mode)
    {
        rect = {maxLoc.x - 3, maxLoc.y - 3, temp.cols + 6, temp.rows + 6};
    }
    else
    {
        rect = {maxLoc.x, maxLoc.y, temp.cols, temp.rows};
    }

    Mat croppedImg = img(rect);
    if (maxVal < 0.18)
    {
        cout << "匹配有问题" << endl;
    }
    cout << "匹配结果：" << maxVal << endl;
    return croppedImg;
}
/**
 * @brief 从样本图像中减去模板图像，得到多画线部分
 * @param formwork 模板图像
 * @param sample 样本图像
 */
void Subtract_Excess(Mat formwork, Mat sample, vector<vector<Point>> &contours_excess)
{
    // 1. 样本的 灰度+二值化（用较高的阈值保留粗线，过滤掉细线）
    Mat formwork_gray, formwork_binary, sample_gray, sample_binary;
    cvtColor(formwork, formwork_gray, COLOR_BGR2GRAY);
    bitwise_not(formwork_gray, formwork_binary);
    //这里不用threshold，因为threshiold会处理细线，导致模板的线条变细，导致第二次减法后的结果不准确，具体见文档说明
    //threshold(formwork_gray, formwork_binary, 50, 255, THRESH_BINARY_INV);

    Mat sample_clean = Remove_AuxiliaryLines(sample); //去除样本图像中的辅助线条
    cvtColor(sample_clean, sample_gray, COLOR_BGR2GRAY);
    threshold(sample_gray, sample_binary, 200, 255, THRESH_BINARY_INV); //这行代码是为了去辅助线//200，255必要时可修改******************************************************** */

    //imshow("formwork_binary", formwork_binary); // 显示模板二值化图像
    // imshow("sample_binary", sample_binary);     // 显示样本二值化图像
    // waitKey(0);

    // 2. 确保图像尺寸一致
    resize(sample_binary, sample_binary, formwork_binary.size());

    // 3. 确保通道数一致，都转为灰度图（1通道）
    if (sample_binary.channels() == 3)
        cvtColor(sample_binary, sample_binary, COLOR_BGR2GRAY);
    if (formwork_binary.channels() == 3)
        cvtColor(formwork_binary, formwork_binary, COLOR_BGR2GRAY);

    // 4. 确保类型一致
    if (sample_binary.type() != formwork_binary.type())
        sample_binary.convertTo(sample_binary, formwork_binary.type());

    // 5. 图像相减
    Mat result_first, result_second;
    subtract(sample_binary, formwork_binary, result_first);
    morphologyEx(result_first, result_first, MORPH_OPEN, getStructuringElement(MORPH_ELLIPSE, Size(3, 3))); // 开运算去噪
    //imshow("First Subtract", result_first);

    // 6. 对模板图像进行膨胀
    Mat formwork_binary_dil;
    GaussianBlur(formwork_binary, formwork_binary_dil, Size(3, 3), 3, 0); // 高斯模糊去噪
    Canny(formwork_binary_dil, formwork_binary_dil, 50, 150);             // Canny边缘检测
    Mat kernel = getStructuringElement(MORPH_ELLIPSE, Size(19, 19));      // 定义形态学操作的结构元素//15,15必要时可修改************************************************* */
    dilate(formwork_binary_dil, formwork_binary_dil, kernel);             // 膨胀操作
    imshow("formwork_binary_dil", formwork_binary_dil);                   // 显示形态学操作后的图像
    waitKey(0);

    // 7. 再次相减
    subtract(result_first, formwork_binary_dil, result_second);
    morphologyEx(result_second, result_second, MORPH_OPEN, getStructuringElement(MORPH_ELLIPSE, Size(3, 3))); // 开运算去噪
    //imshow("Second Subtract", result_second); // 显示最终结果
    vector<vector<Mat>> imgArray = {{formwork_binary, sample_binary, result_first, formwork_binary_dil, result_second}};
    Mat imgstacked = stackImages(imgArray, 0.5);
    imshow("imgstacked", imgstacked);
    waitKey(0);

    // 8. 查找轮廓并绘制
    threshold(result_second, result_second, 80, 255, THRESH_BINARY); // 二值化，去除噪声点
    vector<Vec4i> hierarchy;
    findContours(result_second, contours_excess, hierarchy, RETR_EXTERNAL, CHAIN_APPROX_SIMPLE);
    //drawContours(sample, contours_lack, -1, Scalar(0, 0, 255), 6); // 绘制轮廓
    // namedWindow("Excess Contours", WINDOW_NORMAL | WINDOW_KEEPRATIO);
    // imshow("Excess Contours", sample);
    // waitKey(0);
}

/**
 * @brief 从模板图像中减去样本图像，得到漏画线部分
 * @param formwork 模板图像
 * @param sample 样本图像
 */
void Subtract_Lack(Mat formwork, Mat sample, vector<vector<Point>> &contours_lack)
{
    // 1. 样本的 灰度+二值化（用较高的阈值保留粗线，过滤掉细线）
    Mat formwork_gray, formwork_binary, sample_gray, sample_binary;
    cvtColor(formwork, formwork_gray, COLOR_BGR2GRAY);
    bitwise_not(formwork_gray, formwork_binary);
    //这里不用threshold，因为threshiold会处理细线，导致模板的线条变细，导致第二次减法后的结果不准确，具体见文档说明
    //threshold(formwork_gray, formwork_binary, 50, 255, THRESH_BINARY_INV);

    Mat sample_clean = Remove_AuxiliaryLines(sample); //去除样本图像中的辅助线条
    cvtColor(sample_clean, sample_gray, COLOR_BGR2GRAY);
    threshold(sample_gray, sample_binary, 200, 255, THRESH_BINARY_INV);

    // 2. 确保图像尺寸一致
    resize(sample_binary, sample_binary, formwork_binary.size());

    // 3. 确保通道数一致，都转为灰度图（1通道）
    if (sample_binary.channels() == 3)
        cvtColor(sample_binary, sample_binary, COLOR_BGR2GRAY);
    if (formwork_binary.channels() == 3)
        cvtColor(formwork_binary, formwork_binary, COLOR_BGR2GRAY);

    // 4. 确保类型一致
    if (sample_binary.type() != formwork_binary.type())
        sample_binary.convertTo(sample_binary, formwork_binary.type());

    // 5. 图像相减
    Mat result_first, result_second;
    subtract(formwork_binary, sample_binary, result_first);
    morphologyEx(result_first, result_first, MORPH_OPEN, getStructuringElement(MORPH_ELLIPSE, Size(3, 3))); // 开运算去噪

    // 6. 对样本图像进行膨胀
    Mat sample_binary_dil;
    GaussianBlur(sample_binary, sample_binary_dil, Size(3, 3), 3, 0); // 高斯模糊去噪
    Canny(sample_binary_dil, sample_binary_dil, 50, 150);             // Canny边缘检测
    Mat kernel = getStructuringElement(MORPH_ELLIPSE, Size(15, 15));  // 定义形态学操作的结构元素//9，9必要时可修改************************************************* */
    dilate(sample_binary_dil, sample_binary_dil, kernel);             // 膨胀操作

    // 7. 再次相减
    subtract(result_first, sample_binary_dil, result_second);

    morphologyEx(result_second, result_second, MORPH_OPEN, getStructuringElement(MORPH_RECT, Size(3, 3))); // 开运算去噪
    vector<vector<Mat>> imgArray = {{formwork_binary, sample_binary, result_first, sample_binary_dil, result_second}};
    Mat imgstacked = stackImages(imgArray, 0.5);
    imshow("imgstacked", imgstacked);
    waitKey(0);

    // 8. 查找轮廓并绘制
    threshold(result_second, result_second, 80, 255, THRESH_BINARY); // 二值化，去除噪声点
    vector<Vec4i> hierarchy;
    findContours(result_second, contours_lack, hierarchy, RETR_EXTERNAL, CHAIN_APPROX_SIMPLE);

    //drawContours(sample, contours_lack, -1, Scalar(0, 0, 255), 6); // 绘制轮廓
    // namedWindow("Lack Contours", WINDOW_NORMAL | WINDOW_KEEPRATIO);
    // imshow("Lack Contours", sample);
    // waitKey(0);
}

/**
 * @brief 去除图像中的辅助线条
 * @param img 输入图像
 * @return 去除辅助线条后的图像
 */
Mat Remove_AuxiliaryLines(const Mat &img)
{
    Mat gray, blur, dst, binary, canny, dil, binary_inv;

    Mat imgcontours = img.clone();
    Mat imgpoly = img.clone();
    cvtColor(img, gray, COLOR_BGR2GRAY);
    GaussianBlur(gray, blur, Size(1, 1), 5, 0); // 高斯模糊

    double alpha = 1.3;                                  // 对比度控制
    int beta = 0;                                        // 亮度控制
    blur.convertTo(dst, -1, alpha, beta);                // 调整对比度和亮度
    threshold(dst, binary, 200, 255, THRESH_BINARY_INV); //190,255必要时可修改********************************************* */
    // imshow("binary", binary);
    // waitKey(0);
    morphologyEx(binary, binary, MORPH_OPEN, getStructuringElement(MORPH_ELLIPSE, Size(2, 2))); // 开运算去噪
    bitwise_not(binary, binary_inv);                                                            // 反色
    cvtColor(binary_inv, binary_inv, COLOR_GRAY2BGR);
    return binary_inv;
}
/* --------------------------------------------------------new function---------------------------------------------------------------------*/
/**
 * @brief 分类模板小题（仅用作模板的处理）图像的视图，区分主视图、左视图、俯视图和立体视图（如果有）
 * @param imgWhole 输入输出小题图像对象
 * @param small_Image_idx 小题图像的索引
 * @param view_num 视图数量，3表示没有立体图，4表示有立体图
 * @param flag_Main 输出主视图的左上角(flag_Main[0])和右下角(flag_Main[1])坐标
 * @param flag_Left 输出左视图的左上角(flag_Left[0])和右下角(flag_Left[1])坐标
 * @param flag_Top 输出俯视图的左上角(flag_Top[0])和右下角(flag_Top[1])坐标
 * @note 该函数通过图像处理和几何关系确定各视图的位置，并将视图的一些角点坐标存储在flag1和flag2中
 * 各个视图存储在imgWhole.small_Image[small_Image_idx]的Main、Left、Top成员中
 */
void Classify_Views_new(WholeImage &imgWhole, int small_Image_idx, int view_num,
                        vector<Point2i> &flag_Main, vector<Point2i> &flag_Left, vector<Point2i> &flag_Top)
//view_num为3或4，表示小题图像的视图数量，3表示没有立体图，4表示有立体图,formwork_sample为0表示处理模板，为1表示处理样本
{
    // 1. 预处理图像
    Mat gray, binary;
    Mat kernel = getStructuringElement(MORPH_RECT, Size(3, 3));
    Mat kernel_1 = getStructuringElement(MORPH_RECT, Size(11, 11));
    cvtColor(imgWhole.small_Image[small_Image_idx].originalImage, gray, COLOR_BGR2GRAY);
    threshold(gray, binary, 0, 255, THRESH_BINARY_INV | THRESH_OTSU);
    morphologyEx(binary, binary, MORPH_OPEN, kernel);
    morphologyEx(binary, binary, MORPH_CLOSE, kernel_1);

    // 2. 查找轮廓
    vector<vector<Point>> contours;
    findContours(binary, contours, RETR_EXTERNAL, CHAIN_APPROX_SIMPLE);

    // 3. 保留最大的3个或4个轮廓
    sort(contours.begin(), contours.end(), [](const vector<Point> &a, const vector<Point> &b)
         { return contourArea(a) > contourArea(b); });
    int count = min(view_num, (int)contours.size());

    // 4. 保存所有矩形框
    vector<Rect> rects;
    for (int i = 0; i < count; i++)
    {
        Rect rect = boundingRect(contours[i]);
        rects.push_back(rect);
    }

    // 5. 获取图像右下角坐标
    Mat TEMP = imgWhole.small_Image[small_Image_idx].originalImage.clone();
    Point bottomright(TEMP.cols, TEMP.rows);

    // 6. 如果是有4个视图，找出哪个矩形左上角最接近右下角，该矩形就是立体视图，获取该立体视图矩形的索引
    int skipIndex = -1; // 用于跳过立体视图的索引
    if (rects.size() == 4)
    {
        double minDistance = norm(bottomright - rects[0].tl()); // 初始化最小距离为第一个矩形(rects[0])的左上角到右下角的距离
        skipIndex = 0;                                          //初始化最小距离minDistance是rects[0]的左上角到右下角的距离，所以索引值初始化也为0
        for (int i = 1; i < rects.size(); i++)                  //因为初始化最小距离是从rects[0]开始的，所以循环从1开始
        {
            double distance = norm(bottomright - rects[i].tl());
            if (distance < minDistance)
            {
                minDistance = distance;
                skipIndex = i; // 记录立体图的索引
            }
        }
    }

    // 7. 收集3个视图的左上角坐标和有效的矩形索引
    vector<Point> topleft;    // 用于存储3个视图的左上角坐标
    vector<int> validIndices; // 用于存储有效的矩形索引

    for (int i = 0; i < rects.size(); i++)
    {
        if (i == skipIndex)
            continue; // 如果有4个视图，跳过立体图索引；如果有3个视图，skipIndex=-1，不会跳过任何索引
        topleft.push_back(rects[i].tl());
        validIndices.push_back(i); // 记录有效的矩形索引，无论是3个还是4个视图，validIndices.size()都为3
    }

    // 8. 计算类似 reorder 的几何值
    vector<int> sum, sub;
    for (const auto &pt : topleft)
    {
        sum.push_back(pt.x + pt.y);
        sub.push_back(pt.x - pt.y);
    }

    // 9. 找出对应视图角色
    int idx_main = min_element(sum.begin(), sum.end()) - sum.begin(); // 最靠近左上角，主视图
    int idx_left = max_element(sub.begin(), sub.end()) - sub.begin(); // 最靠近右上角，左视图
    int idx_top = min_element(sub.begin(), sub.end()) - sub.begin();  // 最靠近左下角，俯视图

    // 10. 重新分配
    for (int i = 0; i < validIndices.size(); i++) //无论是3个还是4个视图，validIndices.size()都为3
    {
        int idx = validIndices[i]; // 获取有效矩形的索引
        if (i == idx_main)
        {
            imgWhole.small_Image[small_Image_idx].Main = TEMP(rects[idx]);
            flag_Main.push_back(rects[idx].tl()); // 保存主视图的左上角坐标
            flag_Main.push_back(rects[idx].br()); // 保存主视图的右下角坐标
            // circle(imgWhole.small_Image[small_Image_idx].originalImage, rects[idx].br(), 5, Scalar(0, 0, 255), -1); // 在主视图的右下角画一个红色圆点
            // imshow("originalImage", imgWhole.small_Image[small_Image_idx].originalImage);
            // waitKey(0); // 等待按键
        }
        else if (i == idx_left)
        {
            imgWhole.small_Image[small_Image_idx].Left = TEMP(rects[idx]);
            flag_Left.push_back(rects[idx].tl()); // 保存左视图的左上角坐标
            flag_Left.push_back(rects[idx].br()); // 保存左视图的右下角坐标
        }
        else if (i == idx_top)
        {
            imgWhole.small_Image[small_Image_idx].Top = TEMP(rects[idx]);
            flag_Top.push_back(rects[idx].tl()); // 保存俯视图的左上角坐标
            flag_Top.push_back(rects[idx].br()); // 保存俯视图的右下角坐标
        }
    }
}
/**
 * @brief 初步从样本图像中分割各个视图（主视图、左视图、俯视图等）
 * @param sample_new 输入输出样本图像对象（单个小题）
 * @param formworkWhole 模板小题图像对象（整页模板）
 * @param Topic_index_new 小题图像的索引
 * @param View_num 视图数量，3表示没有立体图，4表示有立体图
 * @note 该函数通过调用Classify_Views_new函数获取各视图的边界位置，并根据这些位置裁剪出样本图像的各个视图,
 * 包括：sample_new.Main、sample_new.Left、sample_new.Top
 */
void getSample_Views(Topic &sample_new, WholeImage &formworkWhole, int Topic_index_new, int View_num)
{
    Mat src = sample_new.Warp_new.clone();
    vector<Point2i> flag_Main, flag_Left, flag_Top;
    //用于存储分类结果的标志点
    //flag_Main[0]:主视图左上角 flag_Main[1]:主视图右下角坐标
    //flag_Left[0]:左视图左上角 flag_Left[1]:左视图右下角坐标
    //flag_Top[0]:俯视图左上角 flag_Top[1]:俯视图右下角坐标
    Classify_Views_new(formworkWhole, Topic_index_new, View_num, flag_Main, flag_Left, flag_Top); //分类模板小题图像视图
#pragma region
    //int cutflag1 = flag_Left[0].x - (flag_Left[0].x - flag_Main[1].x)  / 3;                    //主视图与左视图之间一条垂直线
    int cutflag1 = flag_Left[0].x - (flag_Left[0].x - flag_Main[1].x) * 2 / 3; ////2025-11-29 DMY修改（原来是1/3）
    int cutflag1_1 = flag_Left[0].x - (flag_Left[0].x - flag_Main[1].x) / 3;
    //cutflag1_1新增，用于主视图分割，因为用原来cutflag1分割的话主视图右边缘与图像右边缘离得太近，后续处理会漏掉几个点
    //2025-11-29 DMY新增
    int cutflag2 = flag_Top[0].y - (flag_Top[0].y - flag_Main[1].y) * 2 / 3; //主视图与俯视图之间一条水平线
    int cutflag2_2 = flag_Top[0].y - (flag_Top[0].y - flag_Main[1].y) / 2;
    //cutflag2_2新增，用于主视图分割，因为用原来cutflag2分割的话主视图下边缘与图像下边缘离得太近，后续处理会漏掉几个点
    //2025-12-12 DMY新增
    int cutflag3 = flag_Left[1].x + 30; //左视图右边界+30
    int cutflag4 = flag_Top[1].y + 30;  //俯视图下边界+30
#pragma region Debugging
    // line(src, Point(cutflag1, 0), Point(cutflag1, cutflag2), Scalar(0, 255, 0), 2);
    // line(src, Point(0, cutflag2), Point(src.cols, cutflag2), Scalar(0, 255, 0), 2);
    // rectangle(src, Point(cutflag1 + 20, cutflag2), Point(src.cols, src.rows), Scalar(0, 0, 255), -1);
    // imshow("src", src);
    // waitKey(0);
#pragma endregion

#pragma endregion

    //sample_new.Main = src(Rect(Point(0, 0), Point(cutflag1_1, cutflag2)));
    sample_new.Main = src(Rect(Point(0, 0), Point(cutflag1_1, cutflag2_2))); //2025-11-29/12-12 DMY修改（原来是cutflag1,cutflag2）
    //sample_new.Left = src(Rect(Point(cutflag1, 0), Point(cutflag3 + 30, cutflag2)));//这个地方ROI区域可能超出图像范围，需要注意
    if (cutflag3 > src.cols) //2025-11-28 DMY新增
    {
        cutflag3 = src.cols;
    } //2025-12-12 DMY新增

    sample_new.Left = src(Rect(Point(cutflag1, 0), Point(cutflag3, cutflag2_2))); //2025-11-28/12-12 DMY修改（原来是Point(cutflag3+30, cutflag2)）
    if (cutflag4 > src.rows)                                                      //2025-11-28 DMY新增
    {
        cutflag4 = src.rows;
    } //2025-12-12 DMY新增
    sample_new.Top = src(Rect(Point(0, cutflag2), Point(cutflag1 + 20, cutflag4)));

#pragma region Debugging
    // imshow("Main", sample_new.Main);
    // imshow("Left", sample_new.Left);
    // imshow("Top", sample_new.Top);
    // waitKey(0);
#pragma endregion
}
/**
 * @brief 使用霍夫直线检测找到图像中的水平线和垂直线，并计算它们的交点
 * @param Lines 输入的霍夫直线检测结果
 * @param horizontal_lines_num 需要提取的水平线数量
 * @param vertical_lines_num 需要提取的垂直线数量
 * @param topH_Lines 输出的水平线
 * @param topV_Lines 输出的垂直线
 * @param intersections 输出的交点坐标
 * @note 该函数会过滤掉相似的线条，并对最终结果进行排序，以确保线条按位置顺序排列
 */
void Hough_Borders_Corners_new(
    const vector<Vec4i> &Lines,
    const int &horizontal_lines_num,
    const int &vertical_lines_num,
    vector<Vec4i> &topH_Lines,
    vector<Vec4i> &topV_Lines,
    vector<vector<Point2f>> &intersections)
{
    // 1. 分离水平线和垂直线，并存储其长度和坐标
    vector<pair<double, Vec4i>> horizontal_lines;
    vector<pair<double, Vec4i>> vertical_lines;

    // for (const auto &l : Lines)
    // {
    //     double dx = abs(l[2] - l[0]);
    //     double dy = abs(l[3] - l[1]);
    //     if (dy < 10 && dx > 100)
    //     {
    //         horizontal_lines.push_back({dx, l});
    //     }
    //     else if (dx < 10 && dy > 100)
    //     {
    //         vertical_lines.push_back({dy, l});
    //     }
    // }
    for (const auto &l : Lines)
    {
        double dx = abs(l[2] - l[0]);
        double dy = abs(l[3] - l[1]);
        double length = sqrt(dx * dx + dy * dy);

        // 判断是水平线还是垂直线
        // 改进：使用更灵活的角度判断，而不是严格的阈值
        double angle = atan2(dy, dx) * 180.0 / CV_PI;

        // 水平线：角度接近 0° 或 180°（允许偏差 ±10°）
        if ((angle < 10 || angle > 170) && length > 100)
        {
            horizontal_lines.push_back({length, l});
        }
        // 垂直线：角度接近 90°（允许偏差 ±10°）
        else if ((angle > 80 && angle < 100) && length > 100)
        {
            vertical_lines.push_back({length, l});
        }
    } //2025-12-2 DMY修改

    // 2. 按长度对水平线和垂直线分别进行降序排序
    sort(horizontal_lines.begin(), horizontal_lines.end(), [](const pair<double, Vec4i> &a, const pair<double, Vec4i> &b)
         { return a.first > b.first; });

    sort(vertical_lines.begin(), vertical_lines.end(), [](const pair<double, Vec4i> &a, const pair<double, Vec4i> &b)
         { return a.first > b.first; });

    // 3. 过滤相似线条并提取水平线和垂直线中前三条不重复的线
    const int PIXEL_THRESHOLD = 20; // 定义像素差异阈值
    // a. 遍历排序后的水平线列表
    for (const auto &h_line_pair : horizontal_lines)
    {
        // 如果已经找到3条，就停止搜索
        if (topH_Lines.size() >= horizontal_lines_num)
            break;

        Vec4i current_line = h_line_pair.second;
        bool is_similar = false;

        // 检查当前线是否与已选出的任何一条线过于相似
        // for (const auto &unique_line : topH_Lines)
        // {
        //     // 对于水平线，我们比较它们的Y坐标。l[1]代表起点的y坐标。
        //     if (abs(current_line[1] - unique_line[1]) <= PIXEL_THRESHOLD)
        //     {
        //         is_similar = true;
        //         break; // 发现相似线，跳出内层循环
        //     }
        // }
        for (const auto &unique_line : topH_Lines)
        {
            // 改进：比较Y坐标和X范围的重叠情况
            int y_diff = abs(current_line[1] - unique_line[1]);

            // 获取当前线的X范围
            int current_x_min = min(current_line[0], current_line[2]);
            int current_x_max = max(current_line[0], current_line[2]);

            // 获取已选线的X范围
            int unique_x_min = min(unique_line[0], unique_line[2]);
            int unique_x_max = max(unique_line[0], unique_line[2]);

            // 计算X范围重叠
            int x_overlap = min(current_x_max, unique_x_max) - max(current_x_min, unique_x_min);

            // 如果Y坐标差异小且X范围有显著重叠，则认为相似
            if (y_diff <= PIXEL_THRESHOLD && x_overlap > 50)
            {
                is_similar = true;
                break;
            }
        } //2025-12-2 DMY修改

        // 如果这条线与已选出的线都不相似，就将其加入最终结果列表
        if (!is_similar)
        {
            topH_Lines.push_back(current_line);
        }
    }

    // b. 用同样的方法处理垂直线
    for (const auto &v_line_pair : vertical_lines)
    {
        if (topV_Lines.size() >= vertical_lines_num)
            break;

        Vec4i current_line = v_line_pair.second;
        bool is_similar = false;

        // for (const auto &unique_line : topV_Lines)
        // {
        //     // 对于垂直线，我们比较它们的X坐标。l[0]代表起点的x坐标。
        //     if (abs(current_line[0] - unique_line[0]) <= PIXEL_THRESHOLD)
        //     {
        //         is_similar = true;
        //         break;
        //     }
        // }
        for (const auto &unique_line : topV_Lines)
        {
            // 改进：比较X坐标和Y范围的重叠情况
            int x_diff = abs(current_line[0] - unique_line[0]);

            // 获取当前线的Y范围
            int current_y_min = min(current_line[1], current_line[3]);
            int current_y_max = max(current_line[1], current_line[3]);

            // 获取已选线的Y范围
            int unique_y_min = min(unique_line[1], unique_line[3]);
            int unique_y_max = max(unique_line[1], unique_line[3]);

            // 计算Y范围重叠
            int y_overlap = min(current_y_max, unique_y_max) - max(current_y_min, unique_y_min);

            // 如果X坐标差异小且Y范围有显著重叠，则认为相似
            if (x_diff <= PIXEL_THRESHOLD && y_overlap > 50)
            {
                is_similar = true;
                break;
            }
        } //2025-12-2 DMY修改

        if (!is_similar)
        {
            topV_Lines.push_back(current_line);
        }
    }

    // 4. 对最终结果进行位置排序
    // a. 对水平线按Y坐标升序排序 (从上到下)
    sort(topH_Lines.begin(), topH_Lines.end(), [](const Vec4i &a, const Vec4i &b)
         { return a[1] < b[1]; }); // a[1] 是y1坐标，值越小越靠上
    // b. 对垂直线按X坐标升序排序 (从左到右)
    sort(topV_Lines.begin(), topV_Lines.end(), [](const Vec4i &a, const Vec4i &b)
         { return a[0] < b[0]; }); // a[0] 是x1坐标，值越小越靠左

    // 5. 计算交点
    for (const auto &l_H : topH_Lines)
    {
        vector<Point2f> currentRow;
        for (const auto &l_V : topV_Lines)
        {
            Point2f intersectionPoint;
            if (!findIntersection_new(
                    Point2f(l_H[0], l_H[1]),
                    Point2f(l_H[2], l_H[3]),
                    Point2f(l_V[0], l_V[1]),
                    Point2f(l_V[2], l_V[3]), intersectionPoint))
            {
                continue; // 如果没有交点，跳过
            }
            // Point intersectionPoint = findIntersection(
            //     Point(l_H[0], l_H[1]),
            //     Point(l_H[2], l_H[3]),
            //     Point(l_V[0], l_V[1]),
            //     Point(l_V[2], l_V[3])); //这里没有用intersectionPoint_new，理论上不够安全，因为这里面没有平行线的判定，但实际应用没有出现问题，但为了保险还是改成了上面那种
            currentRow.push_back(intersectionPoint);
        }
        intersections.push_back(currentRow);
    }
}
/**
 * @brief 从整张模板图像分割出小题图像
 * @param formwork 输入的模板图像处理对象
 * @param imgWhole_formwork 输出的小题图像对象
 * @param topic_num 题目数量，支持2或4
 * @note 该函数通过霍夫直线检测找到题目区域的边界线，并根据题目数量划分出各个小题图像，存储在imgWhole_formwork.small_Image中
 */
void Divide_Wrap_Formwork_new(imgprocess &formwork, WholeImage &imgWhole_formwork, const int &topic_num)
{
    // 1. 去掉标题栏，只保留题目区域
    Point2f cut_point = {0, 80}; //这个点是题目栏的左下角点，目的是为了切掉题目栏，只保留题目图像部分
    Rect2f roi(cut_point.x, cut_point.y - 10, formwork.Warp.cols, formwork.Warp.rows - cut_point.y + 10);
    formwork.Topic_All = formwork.Warp(roi);
#pragma region Debugging
    // namedWindow("Formwork Topic_All", WINDOW_NORMAL | WINDOW_KEEPRATIO);
    // imshow("Formwork Topic_All", formwork.Topic_All); //显示模板的题目区域
    // waitKey(0);                                       //等待按键
#pragma endregion

    // 2. 预处理题目区域图像，进行霍夫直线检测
    Mat Gray, Binary, Dilate;
    cvtColor(formwork.Topic_All, Gray, COLOR_BGR2GRAY);
    threshold(Gray, Binary, 200, 255, THRESH_BINARY_INV);
    Mat kernel = getStructuringElement(MORPH_RECT, Size(5, 5));
    dilate(Binary, Dilate, kernel);

    vector<Vec4i> Lines;
    HoughLinesP(Dilate, Lines, 1, CV_PI / 180, 100, 100, 10); //检测直线
#pragma region Display all detected lines for debugging
// for (size_t i = 0; i < Lines.size(); i++)
// {
//     Vec4i l = Lines[i];
//     line(formwork.Topic_All, Point(l[0], l[1]), Point(l[2], l[3]), Scalar(0, 0, 255), 2, LINE_AA);
// }
// namedWindow("Formwork Topic_All", WINDOW_NORMAL | WINDOW_KEEPRATIO);
// imshow("Formwork Topic_All", formwork.Topic_All); //显示模板的题目区域
// waitKey(0);                                       //等待按键
#pragma endregion

    // 3. 根据题目数量提取边界线并计算交点
    vector<vector<Point2f>> intersections;
    Size topic_size;
    switch (topic_num)
    {
    case 4:
    {

        vector<Vec4i> top3H_Lines, top3V_Lines;
        Hough_Borders_Corners_new(Lines, 3, 3, top3H_Lines, top3V_Lines, intersections); //调用新函数
        topic_size = Size(1090, 740);                                                    // 模板中每个小题的标准尺寸为1090*740
        break;                                                                           // case 结束
    }
    case 2:
    {
        vector<Vec4i> top2H_Lines, top3V_Lines;
        Hough_Borders_Corners_new(Lines, 2, 3, top2H_Lines, top3V_Lines, intersections); //调用新函数

        topic_size = Size(1090, 1480); // 模板中每个小题的标准尺寸为1090*740
        break;                         // case 结束
    }

    case 3:
    {
        vector<Vec4i> top3H_Lines, top2V_Lines;
        Hough_Borders_Corners_new(Lines, 3, 2, top3H_Lines, top2V_Lines, intersections); //调用新函数
        topic_size = Size(1560, 1050);                                                   // 模板中每个小题的标准尺寸为1090*740
        break;                                                                           // case 结束
    }
    }
    // 4. 计算透视变换矩阵并裁剪小题图像
    vector<Point2f> dst = {Point2f(0, 0),
                           Point2f(0, topic_size.height),
                           Point2f(topic_size.width, topic_size.height),
                           Point2f(topic_size.width, 0)}; // 目标四边形的角点坐标（逆时针顺序: 左上, 左下, 右下, 右上）
    vector<vector<Point2f>> src;                          // 用于存储所有源四边形角点的列表
    vector<Mat> matrices;                                 // 用于存储所有透视变换矩阵的列表

    if (intersections.size() < 2 || intersections[0].size() < 2)
    {
        cout << "错误: 交点不足，无法形成四边形区域。" << endl;
    }
    else
    {
        // 使用嵌套循环动态生成源四边形并计算矩阵
        // 循环的边界是 size() - 1，以防止访问越界
        for (size_t i = 0; i < intersections.size() - 1; i++)
        {
            for (size_t j = 0; j < intersections[i].size() - 1; j++)
            {
                // 为当前四边形定义源点 (逆时针顺序: 左上, 左下, 右下, 右上)
                vector<Point2f> src_quad = {
                    Point2f(intersections[i][j]),         // 当前网格的左上角
                    Point2f(intersections[i + 1][j]),     // 当前网格的左下角
                    Point2f(intersections[i + 1][j + 1]), // 当前网格的右下角
                    Point2f(intersections[i][j + 1])      // 当前网格的右上角
                };

                // 将当前源四边形添加到列表中
                src.push_back(src_quad);

                // 计算透视变换矩阵
                Mat matrix = getPerspectiveTransform(src_quad, dst);

                // 将计算出的矩阵添加到列表中
                matrices.push_back(matrix);
            }
        }
    }

    for (size_t i = 0; i < matrices.size(); i++)
    {
        Mat warped; //矫正后的小题图像
        Topic sub;  //存储矫正后的小题图像，方便传递给WholeImage imgWhole_formwork结构体
        warpPerspective(formwork.Topic_All, warped, matrices[i], topic_size);
        sub.originalImage = warped;                   // 按区域裁剪出每题图像
        imgWhole_formwork.small_Image.push_back(sub); // 使用 push_back 添加
#pragma region Debugging
        // namedWindow("Warped Image " + to_string(i + 1), WINDOW_NORMAL | WINDOW_KEEPRATIO);
        // imshow("Warped Image " + to_string(i + 1), imgWhole_formwork.small_Image[i].originalImage);
        // waitKey(0); // 等待按键
#pragma endregion
    }
}
/**
 * @brief 判断输入图像是扫描件还是原始照片
 * @param input 输入的图像
 * @return 如果是扫描件返回true，否则返回false
 * @note 该函数通过分析图像的亮度分布和像素值分布来判断图像类型
 * @note 2025-11-28:DMY新增该函数
 */
bool isScannedDocument(const Mat &input)
{
    Mat gray;
    if (input.channels() == 3)
    {
        cvtColor(input, gray, COLOR_BGR2GRAY);
    }
    else
    {
        gray = input.clone();
    }

    int totalPixels = gray.rows * gray.cols;

    // --- 指标 1: 纯白/高亮像素占比 ---
    // 原始照片即使曝光过度，也很少有大面积像素完全等于 255，或者是 >250 的区域通常带有渐变。
    // 扫描件处理后，背景会被强制压到 255。
    int highBrightCount = 0;
    // 设定一个高阈值，比如 250
    int thresholdVal = 250;

    // 快速遍历统计
    for (int i = 0; i < gray.rows; ++i)
    {
        const uchar *row = gray.ptr<uchar>(i);
        for (int j = 0; j < gray.cols; ++j)
        {
            if (row[j] >= thresholdVal)
            {
                highBrightCount++;
            }
        }
    }

    float brightRatio = (float)highBrightCount / totalPixels;

    // --- 指标 2: 最常出现的像素值 (Mode) ---
    // 原始照片的背景通常是一个正态分布，最常出现的像素值不一定是 255。
    // 扫描件的最常出现像素值几乎 100% 是 255。
    int histSize = 256;
    float range[] = {0, 256};
    const float *histRange = {range};
    Mat hist;
    calcHist(&gray, 1, 0, Mat(), hist, 1, &histSize, &histRange);

    double minVal, maxVal;
    Point minLoc, maxLoc;
    minMaxLoc(hist, &minVal, &maxVal, &minLoc, &maxLoc);

    int mostFrequentPixelValue = maxLoc.y; // 出现次数最多的灰度值

    // --- 综合判定逻辑 ---
    // cout << "分析数据:" << endl;
    // cout << "  - 高亮像素(>250)占比: " << brightRatio * 100 << "%" << endl;
    // cout << "  - 众数(出现最多的像素值): " << mostFrequentPixelValue << endl;

    // 判定规则：
    // 1. 如果超过 65% (默认) 的像素都非常亮 (>250)
    // 2. 并且图像中出现最多的那个颜色主要就是纯白 (>=250)
    if (brightRatio > 0.65f && mostFrequentPixelValue >= 250)
    {
        return true; // 判定为扫描件
    }

    return false; // 判定为原始照片
}

/**
 * @brief 检测图像中是否存在完整的边框线（上、下、左、右）
 * @param lines 输入的霍夫直线检测结果
 * @param imgWidth 图像宽度
 * @param imgHeight 图像高度
 * @return 如果存在完整的边框线则返回true，否则返回false
 * @note 该函数通过检查检测到的线条长度和位置来判断是否存在完整的边框线
 * @note 2025-11-28:DMY新增该函数
 */
bool DetectFrameLines(const vector<Vec4i> &lines, int imgWidth, int imgHeight)
{
    bool hasTop = false, hasBottom = false, hasLeft = false, hasRight = false;

    // double w_thresh = imgWidth * 0.8;  // 上下两条长度阈值
    // double h_thresh = imgHeight * 0.8; // 左右两条长度阈值
    // int y_margin = imgHeight * 0.2;   // 上下区域范围
    // int x_margin = imgWidth * 0.2;    // 左右区域范围
    double w_thresh = imgWidth * 0.85;  // 上下两条长度阈值
    double h_thresh = imgHeight * 0.85; // 左右两条长度阈值
    //2025-11-30 DMY修改，不然有的上方比较长的辅助线也会被认为框线，所以增大约束范围，过滤掉这些直线，进而被认为标题栏裁剪不干净
    int y_margin = imgHeight * 0.15; // 上下区域范围
    int x_margin = imgWidth * 0.15;  // 左右区域范围//2025-11-29 DMY修改，也是为了过滤掉一些靠近边缘的辅助线

    int topCount = 0; // 上方区域出现的长直线数量 2025-11-29 DMY新增

    for (auto &L : lines)
    {
        int x1 = L[0], y1 = L[1], x2 = L[2], y2 = L[3];
        double length = hypot(x2 - x1, y2 - y1);

        // ====== 检测上边长直线 ======
        if (length >= w_thresh && (y1 < y_margin && y2 < y_margin))
        {
            topCount++;
            if (topCount >= 2)
            {
                return false; // 上方出现两条长直线，立即失败
            }
            //2025-11-29 DMY新增 if条件和topCount是新增的，为了检测标题栏是否被裁掉，如果没有被裁掉就会检测到2条长直线
            hasTop = true;
        }

        // ====== 检测下边长直线 ======
        if (length >= w_thresh && (y1 > imgHeight - y_margin && y2 > imgHeight - y_margin))
        {
            hasBottom = true;
        }

        // ====== 检测左边长直线 ======
        if (length >= h_thresh && (x1 < x_margin && x2 < x_margin))
        {
            hasLeft = true;
        }

        // ====== 检测右边长直线 ======
        if (length >= h_thresh && (x1 > imgWidth - x_margin && x2 > imgWidth - x_margin))
        {
            hasRight = true;
        }
    }
    return (hasTop && hasBottom && hasLeft && hasRight);
}
/**
 * @brief 对样本图像进行题目区域的矫正和裁剪
 * @param sample 输入的样本图像处理对象
 * @param topic_num 题目数量，支持2或4
 * @return 如果矫正成功返回true，否则返回false
 * @note 该函数通过霍夫直线检测找到小题题目区域的边界线，并根据题目数量确定矫正后的图像尺寸，矫正后的小题图像存储在sample.Wrap_new中
 */
bool Wrap_Sample_new(Topic &sample, const int &topic_num)
{
    // 1.预处理样本图像
    sample.originalImage = sample.originalImage(Rect(Point(1, 1), Point(sample.originalImage.cols - 1, sample.originalImage.rows - 1))); //2026-1-7 DMY新增，将sample.originalImage每个边缘裁掉一个像素，防止边缘干扰霍夫直线检测
    Mat Gray, Blur, Binary, Dilate;
    cvtColor(sample.originalImage, Gray, COLOR_BGR2GRAY);
    //threshold(Gray, Binary, 200, 255, THRESH_BINARY_INV);//2026-1-5 DMY注释
#pragma region //2026-1-5 DMY新增
    GaussianBlur(Gray, Blur, Size(3, 3), 5, 0);
    double alpha = 1.5;
    int beta = 0;
    Blur.convertTo(Binary, -1, alpha, beta);
    threshold(Gray, Binary, 200, 255, THRESH_BINARY_INV);
    erode(Binary, Binary, getStructuringElement(MORPH_ELLIPSE, Size(1, 1)));
    dilate(Binary, Dilate, getStructuringElement(MORPH_RECT, Size(5, 5)));
#pragma endregion

    // 2. 霍夫直线检测
    vector<Vec4i> Lines;
    HoughLinesP(Dilate, Lines, 1, CV_PI / 180, 100, 100, 10); //检测直线

    Mat debugImage = sample.originalImage.clone(); //用于调试的图像

#pragma region //2026-1-5 DMY新增
    // 3. 过滤掉Lines中位于图像中间的所有直线与斜线，保留边缘附近的直线
    float length_thresh = 0.8; //长度阈值，线段长度必须大于图像对应边长的80%
    float edge_ratio = 0.15;   //边缘比例，线段必须靠近图像边缘的15%范围内
    for (size_t i = 0; i < Lines.size(); i++)
    {
        Vec4i l = Lines[i];
        double dx = abs(l[2] - l[0]);
        double dy = abs(l[3] - l[1]);
        double length = hypot(dx, dy);
        //判断线段是否靠近边缘
        if (!((l[0] < sample.originalImage.cols * edge_ratio && l[2] < sample.originalImage.cols * edge_ratio) ||
              (l[0] > sample.originalImage.cols * (1 - edge_ratio) && l[2] > sample.originalImage.cols * (1 - edge_ratio)) ||
              (l[1] < sample.originalImage.rows * edge_ratio && l[3] < sample.originalImage.rows * edge_ratio) ||
              (l[1] > sample.originalImage.rows * (1 - edge_ratio) && l[3] > sample.originalImage.rows * (1 - edge_ratio))))
        {
            Lines.erase(Lines.begin() + i);
            i--;
            continue;
        }
    }
#pragma endregion

    // 4. 将检测到的直线聚类并拟合，获取精简后的线段
    vector<Vec4i> Merged_lines = mergeLines(Lines, 8.0, 20.0, 200.0); //合并相似线段

#pragma region //2026-1-5 DMY新增
    // 5. Merged_lines是边缘直线融合后的结果，以下操作用于从Merged_lines中再次过滤掉短直线，保留长直线
    for (size_t i = 0; i < Merged_lines.size(); i++)
    {
        Vec4i l = Merged_lines[i];
        double dx = abs(l[2] - l[0]);
        double dy = abs(l[3] - l[1]);
        double length = hypot(dx, dy);
        //判断线段是否为长直线
        if ((((l[0] < sample.originalImage.cols * edge_ratio && l[2] < sample.originalImage.cols * edge_ratio) ||
              (l[0] > sample.originalImage.cols * (1 - edge_ratio) && l[2] > sample.originalImage.cols * (1 - edge_ratio))) &&
             length < sample.originalImage.rows * length_thresh) ||
            (((l[1] < sample.originalImage.rows * edge_ratio && l[3] < sample.originalImage.rows * edge_ratio) ||
              (l[1] > sample.originalImage.rows * (1 - edge_ratio) && l[3] > sample.originalImage.rows * (1 - edge_ratio))) &&
             length < sample.originalImage.cols * length_thresh))
        {
            Merged_lines.erase(Merged_lines.begin() + i);
            i--;
            continue;
        }
    }
#pragma endregion

    // 6. 检测边框线完整性
    if (!DetectFrameLines(Merged_lines, sample.originalImage.cols, sample.originalImage.rows)) //2025-11-28 DMY新增边框线完整性检测函数
    {
        // cout << "错误!边框线不完整或边框线距图像边界太远" << endl;
        cout << "批改出错！边框线不完整、边框线距图像边界太远、标题栏没有裁剪" << endl; //2025-11-28 DMY修改提示信息
        return false;
    }

    // 7. 题目有上下左右四条框线，检测这四条框线并求交点，获取样本小题框的四个角点
    vector<Vec4i> top2H_Lines, top2V_Lines;
    vector<vector<Point2f>> intersections;
    Hough_Borders_Corners_new(Merged_lines, 2, 2, top2H_Lines, top2V_Lines, intersections); //2025-11-28 DMY 这个函数没有额外检测，不确定需不需要加

    // 8. 不同题目数量对应不同的矫正尺寸
    Size topic_size;
    switch (topic_num)
    {
    case 4:
        topic_size = Size(1090, 740);
        break;
    case 2:
        topic_size = Size(1090, 1480);
        break;
    case 3:
        topic_size = Size(1560, 1050);
    }

    // 9. 计算透视变换矩阵并矫正图像
    vector<Point2f> dst = {
        Point2f(0, 0),
        Point2f(topic_size.width, 0),
        Point2f(topic_size.width, topic_size.height),
        Point2f(0, topic_size.height)}; // 目标四边形的角点坐标（顺时针顺序: 左上，右上, 右下，左下）

    if (intersections.size() < 2 || intersections[0].size() < 2)
    {
        // cout << "错误!交点不足，无法形成四边形区域。" << endl;
        cout << "批改出错！错误代码：1" << endl; //2025-12-8 DMY修改，统一错误提示格式
        return false;
    }
    else
    {
        Mat matrix;
        // 为当前四边形定义源点 (逆时针顺序: 左上, 左下, 右下, 右上)顺时针顺序: 左上，右上, 右下，左下
        vector<Point2f> src = {
            Point2f(intersections[0][0]), // 当前网格的左上角
            Point2f(intersections[0][1]), // 当前网格的右上角
            Point2f(intersections[1][1]), // 当前网格的右下角
            Point2f(intersections[1][0])  // 当前网格的左下角
        };
        // 计算透视变换矩阵
        matrix = getPerspectiveTransform(src, dst);
        warpPerspective(sample.originalImage, sample.Warp_new, matrix, topic_size);
    }
#pragma region Debugging
    // namedWindow("Warped Image ", WINDOW_NORMAL | WINDOW_KEEPRATIO);
    // imshow("Warped Image ", sample.Warp_new);
    // waitKey(0);
#pragma endregion
    return true;
}
/**
 * @brief 使用ORB特征点匹配算法对两张图像进行匹配，并显示匹配结果
 * @param img1 输入图像1
 * @param img2 输入图像2
 * @note 该函数使用ORB算法检测和描述图像中的关键点，然后使用暴力匹配器进行匹配，并通过RANSAC算法过滤出可靠的匹配点，最后将匹配结果可视化显示
 * （这个函数没有用到）
 */
void Orb_Match_WholeTopic_new(Mat img1, Mat img2)
{
    Mat img1_gray, img2_gray;
    cvtColor(img1, img1_gray, COLOR_BGR2GRAY);
    cvtColor(img2, img2_gray, COLOR_BGR2GRAY);
    int nFeatures = 5000;
    Ptr<ORB> orb_detector = ORB::create(nFeatures);
    vector<KeyPoint> keypoints1, keypoints2;
    Mat descriptors1, descriptors2;
    orb_detector->detectAndCompute(img1_gray, noArray(), keypoints1, descriptors1);
    orb_detector->detectAndCompute(img2_gray, noArray(), keypoints2, descriptors2);
    // for(size_t i=0;i<keypoints1.size();i++)
    // {
    //     circle(img1,keypoints1[i].pt,3,Scalar(255,0,0),-1);
    // }
    // imshow("Keypoints1", img1);
    // waitKey(0);
    cout << "Keypoints in Image 1: " << keypoints1.size() << endl;
    cout << "Keypoints in Image 2: " << keypoints2.size() << endl;
    Ptr<BFMatcher> bf_matcher = BFMatcher::create(NORM_HAMMING);
    vector<vector<DMatch>> knn_matches;
    bf_matcher->knnMatch(descriptors1, descriptors2, knn_matches, 2);
    cout << "Total Matches Found: " << knn_matches.size() << endl;
    const float ratio_thresh = 0.75f;
    vector<DMatch> good_matches;
    for (size_t i = 0; i < knn_matches.size(); i++)
    {
        if (knn_matches[i].size() == 2)
        {
            if (knn_matches[i][0].distance < ratio_thresh * knn_matches[i][1].distance)
            {
                good_matches.push_back(knn_matches[i][0]);
            }
        }
    }
    cout << "Good Matches Found: " << good_matches.size() << endl;
    if (good_matches.size() > 4)
    {
        vector<Point2f> points1, points2;
        for (size_t i = 0; i < good_matches.size(); i++)
        {
            points1.push_back(keypoints1[good_matches[i].queryIdx].pt);
            points2.push_back(keypoints2[good_matches[i].trainIdx].pt);
        }
        Mat mask;
        Mat H = findHomography(points1, points2, RANSAC, 5, mask);
        vector<DMatch> ransac_matches;
        for (int i = 0; i < mask.rows; i++)
        {
            if (mask.at<uchar>(i))
            {
                ransac_matches.push_back(good_matches[i]);
            }
        }
        good_matches = ransac_matches;
        cout << "Inliers after RANSAC: " << good_matches.size() << endl;
    }
    else
    {
        cout << "Not enough good matches to compute homography." << endl;
    }

    Mat img_matches;
    drawMatches(img1, keypoints1, img2, keypoints2, good_matches, img_matches, Scalar::all(-1), Scalar::all(-1), vector<char>(), DrawMatchesFlags::NOT_DRAW_SINGLE_POINTS);

    namedWindow("Good Matches", WINDOW_NORMAL | WINDOW_KEEPRATIO);
    imshow("Good Matches", img_matches);
    waitKey(0);
}
/**
 * @brief 使用FAST算法检测图像中的角点，并在图像上绘制这些角点
 * @param img 输入图像
 * @note 该函数首先将输入图像转换为灰度图，然后使用FAST算法检测角点，并通过非极大值抑制去除冗余角点，最后将检测到的角点绘制在原图上并显示
 * （这个函数没有用到）
 */
void FAST_Corner_Detection_Section_new(Mat img)
{
    //Mat img_clean = Remove_AuxiliaryLines(img);
    rectangle(img, Point(0, 0), Point(80, 80), Scalar(255, 255, 255), -1);
    // 2. 转换为灰度图
    Mat gray, binary;
    cvtColor(img, gray, COLOR_BGR2GRAY);
    threshold(gray, binary, 80, 255, THRESH_BINARY_INV);

    // 3. 创建 FAST 检测器（设置更干净参数）
    Ptr<FastFeatureDetector> fast = FastFeatureDetector::create();
    fast->setThreshold(30);           // 提高阈值，去除弱角点
    fast->setNonmaxSuppression(true); // 启用非极大值抑制

    // 4. 检测关键点
    vector<KeyPoint> keypoints;
    fast->detect(binary, keypoints);

    // 5. 绘制关键点
    Mat output;
    drawKeypoints(img, keypoints, output, Scalar(0, 255, 0), DrawMatchesFlags::DRAW_RICH_KEYPOINTS);

    namedWindow("Img Result with Keypoints", WINDOW_NORMAL | WINDOW_KEEPRATIO);
    imshow("Img Result with Keypoints", output); // 显示带关键点的图像
    waitKey(0);
}
/**
 * @brief 辅助函数：计算点到直线的垂直距离
 * @param p 点
 * @param line 直线
 * @return double 点到直线的垂直距离
 */
double perpendicularDistance(const Point &p, const Vec4i &line) // 辅助函数：计算点到直线的垂直距离
{
    double x1 = line[0], y1 = line[1];
    double x2 = line[2], y2 = line[3];
    double px = p.x, py = p.y;

    double A = y2 - y1;
    double B = x1 - x2;
    double C = -A * x1 - B * y1;

    if (A == 0 && B == 0)
    {
        return sqrt(pow(px - x1, 2) + pow(py - y1, 2));
    }

    return abs(A * px + B * py + C) / sqrt(A * A + B * B);
}
/**
 * @brief 将HoughLinesP检测出的线段进行聚类和拟合。
 * @param lines HoughLinesP的输出
 * @param angle_threshold_deg 角度相似性阈值（度）
 * @param distance_threshold 垂直线之间最大允许线段间隙（像素）
 * @param gap_threshold 水平线之间最大允许的线段间隙（像素）
 * @return vector<Vec4i> 合并后的线段列表
 * @note 2026-1-6 DMY修改：修复了角度归一化、角度差计算和聚类基准等问题，提高了线段合并的准确性
 */
#pragma region
// vector<Vec4i> mergeLines(const vector<Vec4i> &lines, double angle_threshold_deg, double distance_threshold)
// {
//     if (lines.empty())
//     {
//         return {};
//     }

//     // 1. 计算每条线的角度并存入结构体
//     vector<LineProperties> line_properties;
//     for (const auto &line : lines)
//     {
//         double angle = atan2(static_cast<double>(line[3] - line[1]), static_cast<double>(line[2] - line[0])) * 180.0 / CV_PI;
//         // --- 修复 1：归一化角度到 [0, 180) ---
//         if (angle < 0.0)
//         {
//             angle += 180.0; // 将 (-180, 0) 映射到 (0, 180)
//         }
//         if (angle >= 180.0)
//         {
//             angle -= 180.0; // 将 180 映射到 0
//         }
//         line_properties.push_back({line, angle, false});
//     }

//     // 2. 按角度进行聚类
//     vector<vector<Vec4i>> clusters;
//     for (size_t i = 0; i < line_properties.size(); ++i)
//     {
//         if (line_properties[i].used)
//         {
//             continue;
//         }

//         vector<Vec4i> current_cluster;
//         current_cluster.push_back(line_properties[i].line);
//         line_properties[i].used = true;

//         // --- 修复 2：使用种子线的角度作为比较基准，而不是动态平均值 ---
//         double seed_angle = line_properties[i].angle;
//         // double current_angle_sum = line_properties[i].angle; // 不再需要

//         for (size_t j = i + 1; j < line_properties.size(); ++j)
//         {
//             if (line_properties[j].used)
//             {
//                 continue;
//             }

//             // double avg_angle = current_angle_sum / current_cluster.size(); // 不再使用
//             // --- 修复 3：使用 180 度环绕来计算角度差 ---
//             double angle_diff = abs(line_properties[j].angle - seed_angle);
//             angle_diff = min(angle_diff, 180.0 - angle_diff); // 处理 0/180 度的环绕

//             if (angle_diff < angle_threshold_deg)
//             {
//                 Vec4i candidate_line = line_properties[j].line;
//                 Point candidate_midpoint((candidate_line[0] + candidate_line[2]) / 2, (candidate_line[1] + candidate_line[3]) / 2);

//                 //使用簇中的第一条线作为代表线
//                 Vec4i representative_line = current_cluster[0];

//                 if (perpendicularDistance(candidate_midpoint, representative_line) < distance_threshold)
//                 {
//                     current_cluster.push_back(candidate_line);
//                     line_properties[j].used = true;
//                     //current_angle_sum += line_properties[j].angle;// 不再需要
//                 }
//             }
//         }
//         clusters.push_back(current_cluster);
//     }

//     // 3. 对每个簇进行拟合并找出最终线段
//     vector<Vec4i> merged_lines;
//     for (const auto &cluster : clusters)
//     {
//         if (cluster.size() < 2)
//         { // 如果簇中只有一条线，则不处理（或直接添加）
//             //merged_lines.push_back(cluster[0]);
//             continue;
//         }

//         vector<Point> points;
//         for (const auto &line : cluster)
//         {
//             points.emplace_back(line[0], line[1]);
//             points.emplace_back(line[2], line[3]);
//         }

//         Vec4f line_params;
//         fitLine(points, line_params, DIST_L2, 0, 0.01, 0.01);

//         double vx = line_params[0];
//         double vy = line_params[1];
//         double x0 = line_params[2];
//         double y0 = line_params[3];

//         vector<double> t_values;
//         for (const auto &p : points)
//         {
//             t_values.push_back((p.x - x0) * vx + (p.y - y0) * vy);
//         }

//         double t_min = *std::min_element(t_values.begin(), t_values.end());
//         double t_max = *std::max_element(t_values.begin(), t_values.end());

//         Point start_point(static_cast<int>(x0 + t_min * vx), static_cast<int>(y0 + t_min * vy));
//         Point end_point(static_cast<int>(x0 + t_max * vx), static_cast<int>(y0 + t_max * vy));

//         merged_lines.push_back({start_point.x, start_point.y, end_point.x, end_point.y});
//     }

//     return merged_lines;
// }
#pragma endregion
vector<Vec4i> mergeLines(const vector<Vec4i> &lines, double angle_threshold_deg, double distance_threshold, double gap_threshold)
{
    if (lines.empty())
    {
        return {};
    }

    // 1. 计算每条线的角度、长度并存入结构体
    vector<LineProperties> line_properties;
    for (const auto &line : lines)
    {
        double dx = line[2] - line[0];
        double dy = line[3] - line[1];
        double angle = atan2(dy, dx) * 180.0 / CV_PI;
        double len = sqrt(dx * dx + dy * dy); // 计算长度

        // 归一化角度到 [0, 180)
        if (angle < 0.0)
            angle += 180.0;
        if (angle >= 180.0)
            angle -= 180.0;

        line_properties.push_back({line, angle, len, false});
    }

    // [修改 3] 解决顺序依赖性：按线段长度降序排序
    // 这样每次聚类都会以最长的线段作为“种子” (Seed)，结果更稳定、准确
    sort(line_properties.begin(), line_properties.end(), [](const LineProperties &a, const LineProperties &b)
         { return a.length > b.length; });

    // 2. 按角度、垂直距离、纵向间隙进行聚类
    vector<vector<Vec4i>> clusters;
    for (size_t i = 0; i < line_properties.size(); ++i)
    {
        if (line_properties[i].used)
            continue;

        vector<Vec4i> current_cluster;
        current_cluster.push_back(line_properties[i].line);
        line_properties[i].used = true;

        double seed_angle = line_properties[i].angle;
        Vec4i seed_line = line_properties[i].line; // 种子线段

        // 预计算种子线段的方向向量和长度，用于 [修改 1] 的投影计算
        Point2d seed_vec(seed_line[2] - seed_line[0], seed_line[3] - seed_line[1]);
        double seed_len = sqrt(seed_vec.x * seed_vec.x + seed_vec.y * seed_vec.y);
        Point2d seed_unit_vec = seed_vec / (seed_len + 1e-6); // 单位向量

        for (size_t j = i + 1; j < line_properties.size(); ++j)
        {
            if (line_properties[j].used)
                continue;

            // --- A. 检查角度 ---
            double angle_diff = abs(line_properties[j].angle - seed_angle);
            angle_diff = min(angle_diff, 180.0 - angle_diff);

            if (angle_diff < angle_threshold_deg)
            {
                Vec4i candidate = line_properties[j].line;
                Point p1(candidate[0], candidate[1]);
                Point p2(candidate[2], candidate[3]);

                // --- [修改 2] 解决距离判定简化：检查两端点到种子线的垂直距离 ---
                // 只有两个端点都足够靠近，才认为是共线，避免X型交叉误判
                double dist1 = perpendicularDistance(p1, seed_line);
                double dist2 = perpendicularDistance(p2, seed_line);

                if (dist1 < distance_threshold && dist2 < distance_threshold)
                {
                    // --- [修改 1] 解决纵向间隙问题：检查共线方向上的间隙 ---
                    // 将候选线段的端点投影到种子直线上，检查投影区间与种子区间的关系
                    // 种子区间在自身坐标系下是 [0, seed_len]

                    // 计算候选点相对于种子起点的向量
                    Point2d vec_p1(p1.x - seed_line[0], p1.y - seed_line[1]);
                    Point2d vec_p2(p2.x - seed_line[0], p2.y - seed_line[1]);

                    // 投影值 t = vec · unit_vec
                    double t1 = vec_p1.x * seed_unit_vec.x + vec_p1.y * seed_unit_vec.y;
                    double t2 = vec_p2.x * seed_unit_vec.x + vec_p2.y * seed_unit_vec.y;

                    double t_min = min(t1, t2);
                    double t_max = max(t1, t2);

                    // 判断间隙：
                    // 如果 t_max < -gap，说明候选线在种子线“后面”很远
                    // 如果 t_min > seed_len + gap，说明候选线在种子线“前面”很远
                    // 否则，说明有重叠或者间隙在允许范围内
                    bool is_disjoint_left = t_max < -gap_threshold;
                    bool is_disjoint_right = t_min > seed_len + gap_threshold;

                    if (!is_disjoint_left && !is_disjoint_right)
                    {
                        current_cluster.push_back(candidate);
                        line_properties[j].used = true;
                    }
                }
            }
        }
        clusters.push_back(current_cluster);
    }

    // 3. 对每个簇进行拟合
    vector<Vec4i> merged_lines;
    for (const auto &cluster : clusters)
    {
        // [修改 4] 解决数据丢失：保留孤立线段
        // 即使簇中只有一条线，也应该保留，否则会漏检
        if (cluster.size() < 1)
            continue;

        // 如果只有一条线，直接添加，不需要拟合 (节省性能)
        if (cluster.size() == 1)
        {
            merged_lines.push_back(cluster[0]);
            continue;
        }

        vector<Point> points;
        for (const auto &line : cluster)
        {
            points.emplace_back(line[0], line[1]);
            points.emplace_back(line[2], line[3]);
        }

        Vec4f line_params;
        fitLine(points, line_params, DIST_L2, 0, 0.01, 0.01);

        double vx = line_params[0];
        double vy = line_params[1];
        double x0 = line_params[2];
        double y0 = line_params[3];

        vector<double> t_values;
        for (const auto &p : points)
        {
            t_values.push_back((p.x - x0) * vx + (p.y - y0) * vy);
        }

        double t_min = *std::min_element(t_values.begin(), t_values.end());
        double t_max = *std::max_element(t_values.begin(), t_values.end());

        Point start_point(static_cast<int>(x0 + t_min * vx), static_cast<int>(y0 + t_min * vy));
        Point end_point(static_cast<int>(x0 + t_max * vx), static_cast<int>(y0 + t_max * vy));

        merged_lines.push_back({start_point.x, start_point.y, end_point.x, end_point.y});
    }

    return merged_lines;
}
/**
 * @brief 绘制带有坐标轴、网格，并同时显示原始和光滑直方图的函数
 * @param img 输入的灰度图像
 * @note 该函数计算输入图像的灰度直方图，使用高斯模糊对直方图进行平滑处理，并在一个带有坐标轴和网格的画布上绘制原始和光滑后的直方图曲线。
  它还智能地缩放Y轴以突出显示细节，忽略背景峰值。
  *@note 2026-1-9：DMY新增函数
 */
void showSmoothedHistogramWithAxes(const Mat &img)
{
    // --- 1. 计算原始直方图 ---
    Mat hist;
    int histSize = 256;
    float range[] = {0, 256};
    const float *histRange = {range};
    calcHist(&img, 1, 0, Mat(), hist, 1, &histSize, &histRange, true, false);

    // --- 2. 计算光滑直方图 (关键步骤!) ---
    // 我们使用 1D 高斯模糊来平滑直方图数据
    Mat smoothedHist;
    // Size(1, 19) 中的 19 是核大小（必须是奇数）。数值越大，曲线越光滑，但细节丢失越多。
    // sigmaX=5.0 是高斯核的标准差。数值越大，平滑效果越强。
    // 你可以根据需要调整这两个参数 (例如: Size(1, 19), 5.0 或 Size(1, 21), 5.0)
    GaussianBlur(hist, smoothedHist, Size(1, 19), 5.0);

    smoothedHist.at<float>(0) = max(hist.at<float>(0), hist.at<float>(1));                     //强制修正：平滑算法会把最左侧的高峰拉低，这里手动把它赋值回原始大小
    smoothedHist.at<float>(1) = (smoothedHist.at<float>(0) + smoothedHist.at<float>(2)) / 2.0; //为了让线条连接稍微自然一点，可以顺便修正一下第1位

    // --- 3. 智能缩放 (忽略背景峰值，以原始直方图为准) ---
    double maxVal = 0;
    // 只在 0-240 (黑~灰) 范围内寻找最大值，以便放大细节
    minMaxLoc(hist.rowRange(0, 240), 0, &maxVal);

    // 防止全白图片导致除零错误
    if (maxVal < 10)
        minMaxLoc(hist, 0, &maxVal);

    // --- 4. 画布设置 (保持不变) ---
    int margin_l = 60;
    int margin_b = 40;
    int margin_t = 30;
    int margin_r = 20;
    int canvas_w = 800;
    int canvas_h = 500;
    int plot_w = canvas_w - margin_l - margin_r;
    int plot_h = canvas_h - margin_t - margin_b;

    Mat histImage(canvas_h, canvas_w, CV_8UC3, Scalar(255, 255, 255));

    // --- 5. 绘制坐标轴和网格 (保持不变) ---
    // A. Y 轴
    int num_y_grids = 5;
    for (int i = 0; i <= num_y_grids; i++)
    {
        int val = cvRound(maxVal * i / num_y_grids);
        int y_pos = margin_t + plot_h - (i * plot_h / num_y_grids);
        line(histImage, Point(margin_l, y_pos), Point(canvas_w - margin_r, y_pos), Scalar(230, 230, 230), 1);
        putText(histImage, to_string(val), Point(5, y_pos + 5), FONT_HERSHEY_SIMPLEX, 0.4, Scalar(0, 0, 0), 1);
    }
    // B. X 轴
    int x_ticks[] = {0, 50, 100, 150, 200, 255};
    for (int tick : x_ticks)
    {
        int x_pos = margin_l + (tick * plot_w / 256);
        line(histImage, Point(x_pos, margin_t), Point(x_pos, canvas_h - margin_b), Scalar(230, 230, 230), 1);
        line(histImage, Point(x_pos, canvas_h - margin_b), Point(x_pos, canvas_h - margin_b + 5), Scalar(0, 0, 0), 2);
        putText(histImage, to_string(tick), Point(x_pos - 10, canvas_h - 10), FONT_HERSHEY_SIMPLEX, 0.5, Scalar(0, 0, 0), 1);
    }
    rectangle(histImage, Point(margin_l, margin_t), Point(canvas_w - margin_r, canvas_h - margin_b), Scalar(0, 0, 0), 2);

    // --- 6. 绘制直方图曲线 ---

    // 定义一个lambda函数来简化绘图坐标计算
    auto getPoint = [&](const Mat &data, int i)
    {
        float binVal = min(data.at<float>(i), (float)maxVal); // 限制最大值
        int x = margin_l + (i * plot_w / 256);
        int y = margin_t + plot_h - cvRound(binVal * plot_h / maxVal);
        return Point(x, y);
    };

    // A. 绘制原始直方图 (蓝色细线)
    for (int i = 1; i < histSize; i++)
    {
        line(histImage, getPoint(hist, i - 1), getPoint(hist, i), Scalar(255, 0, 0), 1, LINE_AA);
    }

    // B. 绘制光滑直方图 (红色粗线)
    for (int i = 1; i < histSize; i++)
    {
        line(histImage, getPoint(smoothedHist, i - 1), getPoint(smoothedHist, i), Scalar(0, 0, 255), 2, LINE_AA);
    }

    // --- 7. 添加图例和说明 ---
    putText(histImage, "Y-Axis Zoomed (Background Cropped)", Point(margin_l + 10, margin_t - 10), FONT_HERSHEY_SIMPLEX, 0.5, Scalar(100, 100, 100), 1);

    // 图例框
    int legend_x = canvas_w - margin_r - 150;
    int legend_y = margin_t + 20;
    rectangle(histImage, Point(legend_x - 10, legend_y - 15), Point(legend_x + 140, legend_y + 35), Scalar(200, 200, 200), 1);

    // 图例内容
    line(histImage, Point(legend_x, legend_y), Point(legend_x + 30, legend_y), Scalar(255, 0, 0), 1);
    putText(histImage, "Original (Noisy)", Point(legend_x + 35, legend_y + 5), FONT_HERSHEY_SIMPLEX, 0.5, Scalar(0, 0, 0), 1);

    line(histImage, Point(legend_x, legend_y + 20), Point(legend_x + 30, legend_y + 20), Scalar(0, 0, 255), 2);
    putText(histImage, "Smoothed (Fit)", Point(legend_x + 35, legend_y + 25), FONT_HERSHEY_SIMPLEX, 0.5, Scalar(0, 0, 0), 1);

    // --- 8. 显示 ---
    imshow("Smoothed Histogram Comparison", histImage);
    waitKey(0);
}
/**
 * @brief 根根据输入的灰度图得到图像直方图，并自动计算最佳阈值
 * @param img 输入的灰度图像
 * @param optimalThreshold 输出的最佳阈值
 * @return Mat 使用计算得到的最佳阈值进行二值化处理后的图像
 * @note 逻辑如下：
 * 1. 统计灰度值在0处像素。
 * 2. 如果 sum > 200 (左侧明显很大)，返回 150。
 * 3.1 如果 sum < 200 (左侧较小)，寻找右侧第一个谷值并返回该位置作为阈值。
 * 3.2 如果 sum < 200 (左侧较小)，且从右到左一路平坦或单调，未检测到有效谷值，使用备用值200。
 * @note 2026-1-9: DMY新增该函数
 */
Mat findOptimalThreshold(const Mat &img, int &optimalThreshold)
{
    Mat Gray, Blur, Dst, Binary, Erode, Dilate;
    if (img.channels() != 1)
    {
        cvtColor(img, Gray, COLOR_BGR2GRAY);
    }
    else
    {
        Gray = img.clone();
    }

    // 1. 计算直方图
    Mat hist;
    const int channels[1] = {0};  // 通道索引
    float inRanges[2] = {0, 255}; // 灰度范围
    const float *ranges[1] = {inRanges};
    const int bins[1] = {256}; // 直方图维度
    calcHist(&Gray, 1, channels, Mat(), hist, 1, bins, ranges);

    // 2. 统计最左侧（灰度值0）的像素总数
    float leftPixelCount = 0;
    leftPixelCount = max(hist.at<float>(0), hist.at<float>(1)); //2026-1-12 DMY修改，将hist.at<float>(0)修改为max(hist.at<float>(0), hist.at<float>(1))以防止噪声影响

    // 3. 根据统计结果返回对应的阈值
    if (leftPixelCount > 200)
    {
        // 情况1：左侧像素数明显很大
        optimalThreshold = 150;
    }
    else
    {
        // 情况2：左侧不大，需要寻找右侧的第一个谷值

        // 3.1 直方图平滑处理 (去除噪声)
        // 使用高斯模糊平滑直方图，Size(1, 21)表示核大小（奇数），越大越平滑
        Mat smoothHist;
        GaussianBlur(hist, smoothHist, Size(1, 21), 5); // Size(1, 21), 5必要时可修改**************************************** */

        // 3.2 从右往左寻找第一个谷值
        // 从 250 开始而不是 255，是为了避开边界效应
        // 到 20 结束，避免把笔迹本身或极暗区域误判为谷值
        int valleyIdx = -1;
        for (int i = 250; i > 20; i--)
        {
            float curr = smoothHist.at<float>(i);
            float right = smoothHist.at<float>(i + 1); // 右边邻居
            float left = smoothHist.at<float>(i - 1);  // 左边邻居

            // 判断是否为谷底：比左边小（或等），且比右边小（严格）
            // 注意：因为我们是从右往左遍历，所以是一个"下坡"接"上坡"的过程
            if (curr <= right && curr < left)
            {
                valleyIdx = i;
                break; // 找到第一个谷值就停止
            }
        }
        // 3.3 返回结果
        if (valleyIdx != -1)
        {
            // 可以在这里打印调试信息
            // cout << "检测到右侧第一个谷值位置: " << valleyIdx << endl;
            optimalThreshold = valleyIdx;
        }
        else
        {
            // 如果从右到左一路平坦或单调，未检测到有效谷值，使用备用值
            //cout << "未检测到有效谷值，使用备用阈值200" << endl;
            optimalThreshold = 200;
        }
    }
    //cout << "最终计算得到的最佳阈值: " << optimalThreshold << endl;
    threshold(Gray, Binary, optimalThreshold, 255, THRESH_BINARY_INV);
    morphologyEx(Binary, Dilate, MORPH_OPEN, getStructuringElement(MORPH_ELLIPSE, Size(2, 2)));
    return Dilate;
}
/**
 * @brief 对样本图像的单个视图进行矫正和裁剪
 * @param img_views 输入的样本视图图像
 * @param temp_views 输入的模板视图图像（用到的是模板视图图像的尺寸）
 * @param optimalThreshold 输出的最佳阈值
 * @return Mat 矫正和裁剪后的样本视图图像
 * @note 2026-1-9: DMY修改该函数，使用findOptimalThreshold函数替代Remove_AuxiliaryLines函数，相应img_views_clean变量也被注释掉，后续有img_views_clean的改为了img_views
 */
Mat Views_Divide_Wrap(const Mat &img_views, const Mat &temp_views, int &optimalThreshold)
{
#pragma region
    // 1. 去除辅助线
    //Mat img_views_clean = Remove_AuxiliaryLines(img_views);
    // imshow("img_views_clean", img_views_clean);
    // waitKey(0);
    // 2. 霍夫直线检测，找出样本中的所有线段
    //Mat Gray, Binary, Dilate;
    //cvtColor(img_views_clean, Gray, COLOR_BGR2GRAY);
    //threshold(Gray, Binary, 200, 255, THRESH_BINARY_INV);
    //dilate(Binary, Dilate, getStructuringElement(MORPH_ELLIPSE, Size(2, 2)));//2026-1-9 DMY修改为使用findOptimalThreshold函数
#pragma endregion

    Mat img_views_gray;
    cvtColor(img_views, img_views_gray, COLOR_BGR2GRAY);
    //showSmoothedHistogramWithAxes(img_views_gray);
    Mat Dilate = findOptimalThreshold(img_views_gray, optimalThreshold);

#pragma region Debugging
    // imshow("Dilate", Dilate);
    // waitKey(0);
#pragma endregion

    vector<Vec4i> Lines, Remove_Edge_Lines;
    HoughLinesP(Dilate, Lines, 1, CV_PI / 180, 30, 25, 5); //检测直线//30，25必要时可修改********************************************
    Mat img_lines = img_views.clone();
#pragma region Debugging
    // for (size_t i = 0; i < Lines.size(); i++)
    // {
    //     Vec4i l = Lines[i];
    //     line(img_lines, Point(l[0], l[1]), Point(l[2], l[3]), Scalar(255, 0, 0), 1, LINE_AA);
    // }
    // cout << "lines size: " << Lines.size() << endl;
    // imshow("img_lines", img_lines);
    // waitKey(0);
#pragma endregion

    // 3. 去除一些干扰线段
    /*  a. 靠近图像边缘的线段（这些靠近边缘的线段可能是题目边框线），
        b. 靠近右下角的斜线段（主要是左视图中右下角可能有立体图的一些线条存在），
        c. 靠近左上角的短线段（主要是主视图左上角题目序号也可能被识别为线段）*/
    Mat img_Remove_Edge_Lines = img_views.clone();
    for (size_t i = 0; i < Lines.size(); i++)
    {
        Vec4i l = Lines[i];
        //a. 靠近图像边缘的线段
        // if ((l[0] < 10 && l[2] < 10) || (l[1] < 10 && l[3] < 10) ||
        //     (l[0] > img_views_clean.cols - 10 && l[2] > img_views_clean.cols - 10) ||
        //     (l[1] > img_views_clean.rows - 10 && l[3] > img_views_clean.rows - 10))
        if ((l[0] < 10 && l[2] < 10) || (l[1] < 10 && l[3] < 10) ||
            (l[0] > img_views.cols - 3 && l[2] > img_views.cols - 3) ||
            (l[1] > img_views.rows - 3 && l[3] > img_views.rows - 3))
        //10改为3，因为有的题主视图与左视图距离比较近，那么主视图分割后有的线比较靠近图的右边缘，这些线不应该被过滤掉
        //2025-11-29/12-12 DMY修改
        {
            continue;
        }

        //b. 靠近右下角的斜线段
        bool is_in_corner = (abs(l[0] - img_views.cols) < 180 && abs(l[1] - img_views.rows) < 85) &&
                            (abs(l[2] - img_views.cols) < 180 && abs(l[3] - img_views.rows) < 85); //180，85*****************************************************
        if (is_in_corner)
        {
            double dx = l[2] - l[0];
            double dy = l[3] - l[1];

            // 检查dx是否为0，避免除零错误
            if (abs(dx) > 1e-3) // 如果不是垂直线
            {
                double slope = abs(dy / dx);
                //如果是斜线，这个范围是16.7度到71.6度之间的斜线，可以根据需要调整这个范围*****************************************
                if (slope > 0.3 && slope < 3.0) //2026-1-28 DMY新增slope<3.0这个条件
                {
                    continue; // 忽略
                }
            }
            // 如果是垂直线(dx为0)，我们不认为它是需要忽略的斜线，所以不做任何事，让它通过
        }

        //c. 靠近左上角的短线段
        bool is_in_top_left = (l[0] < 150 && l[1] < 80) && (l[2] < 150 && l[3] < 80); //2026-1-28 DMY修改左上角范围，由（80，80）改为（150，80）
        double line_length = sqrt(pow(l[2] - l[0], 2) + pow(l[3] - l[1], 2));
        if (is_in_top_left && line_length < 100)
        {
            continue;
        }

        Remove_Edge_Lines.push_back(l);
        line(img_Remove_Edge_Lines, Point(l[0], l[1]), Point(l[2], l[3]), Scalar(0, 0, 255), 1, LINE_AA);
    }
#pragma region Debugging
    // cout << "Remove_Edge_Lines size: " << Remove_Edge_Lines.size() << endl;
    // imshow("img_Remove_Edge_Lines", img_Remove_Edge_Lines);
    // waitKey(0);
#pragma endregion

    // 4. 将检测到的直线聚类并拟合，获取精简后的线段
    vector<Vec4i> Merged_lines = mergeLines(Remove_Edge_Lines, 8.0, 20.0, 200.0); //合并相似线段//8.0，20.0必要时可修改*****************************************
    Mat img_Merged_lines = img_views.clone();
#pragma region Debugging
    // for (const auto &l : Merged_lines)
    // {
    //     line(img_Merged_lines, Point(l[0], l[1]), Point(l[2], l[3]), Scalar(0, 255, 0), 2, LINE_AA);
    // }
    // rectangle(img_Merged_lines, Point(img_Merged_lines.cols - 150, img_Merged_lines.rows - 85), Point(img_Merged_lines.cols, img_Merged_lines.rows), Scalar(255, 0, 0), 1); //遮挡右下角
    // cout << "Merged lines size: " << Merged_lines.size() << endl;
    // imshow("Merged Lines (Green)", img_Merged_lines);
    // waitKey(0);
#pragma endregion

    // 5. 计算所有线段的交点，为了后续求这些交点的最小外接矩形（不直接求线段的最小外接矩形是因为检测到的线段可能不是图形线，而是辅助线）
    vector<Point> intersections;
    for (size_t i = 0; i < Merged_lines.size(); i++)
    {
        for (size_t j = i + 1; j < Merged_lines.size(); j++)
        {
            // --------------- 夹角判断逻辑：如果两条直线接近于平行的状态，那么不要计算这两条直线的交点 ---------------------
            Vec4i line1 = Merged_lines[i];
            Vec4i line2 = Merged_lines[j];

            // 创建两条线的方向向量
            double v1_x = (double)line1[2] - line1[0];
            double v1_y = (double)line1[3] - line1[1];
            double v2_x = (double)line2[2] - line2[0];
            double v2_y = (double)line2[3] - line2[1];

            // 计算向量的模（长度）
            double mag1 = sqrt(v1_x * v1_x + v1_y * v1_y);
            double mag2 = sqrt(v2_x * v2_x + v2_y * v2_y);

            // 防止除以0（如果线段长度为0）
            if (mag1 < 1e-6 || mag2 < 1e-6)
            {
                continue;
            }

            // 计算点积
            double dot_product = v1_x * v2_x + v1_y * v2_y;

            // 计算夹角余弦值的绝对值
            double cos_theta_abs = abs(dot_product / (mag1 * mag2));

            // 如果余弦值大于阈值，说明两线接近平行，跳过
            if (cos_theta_abs > 0.99) //夹角小于约8度//0.99必要时可修改*************************************************
            {
                continue;
            }
            // --------------------------------------- 夹角判断逻辑结束 ---------------------------------------------------

#pragma region intersection check
            // 计算线段延长25单位后线段的交点
            Point2f intersectionPoint;
            if (!findExtendedIntersection(
                    Point2f(static_cast<float>(line1[0]), static_cast<float>(line1[1])),
                    Point2f(static_cast<float>(line1[2]), static_cast<float>(line1[3])),
                    Point2f(static_cast<float>(line2[0]), static_cast<float>(line2[1])),
                    Point2f(static_cast<float>(line2[2]), static_cast<float>(line2[3])),
                    25.0f, intersectionPoint, img_Merged_lines))
            {
                continue; // 如果没有找到交点，跳过
            }

#pragma endregion
            //2025-11-30 DMY有一个想法：下面这个判断其实也可以不要，因为之前初步截取视图的方法变了，并且上面过滤直线的时候也针对立体图的线做了过滤-------------------------------
            //检查交点是否在图像范围内(加个边距10像素),因为左视图可能因为立体视图没有截干净，立体视图的线与其它图形线相交，而这个交点是无效的
            // if (intersectionPoint.x >= 0 && intersectionPoint.x < img_views_clean.cols - 20 &&
            //     intersectionPoint.y >= 0 && intersectionPoint.y < img_views_clean.rows - 20) //20必要时可修改****************************** */
            if (intersectionPoint.x >= 0 && intersectionPoint.x < img_views.cols - 5 &&
                intersectionPoint.y >= 0 && intersectionPoint.y < img_views.rows - 5)
            //2025-11-28 DMY修改参数为10，因为组合体的图缝隙比较小，边距太大，把该留的点都去掉了
            //2025-12-12 DMY修改参数为5，边距太大，把该留的点都去掉了
            {
                intersections.push_back(intersectionPoint);
                circle(img_Merged_lines, intersectionPoint, 5, Scalar(255, 0, 0), -1);
            }
        }
    }
#pragma region Debugging
    // imshow("Merged Lines (Green)", img_Merged_lines);
    // waitKey(0);
#pragma endregion

    // 6. 根据这些点求出一个最小外接矩形，并将矩形的角点进行排序
    Mat img_rect = img_views.clone();
    Rect minRect;
    Point2f rectPoints[4]; //从rectPoints[0]到rectPoints[3]依次为左上，右上，右下，左下（顺时针）
    vector<Point2f> rectPoints_new;
    if (intersections.size() >= 4)
    {
        minRect = boundingRect(intersections);
        rectangle(img_rect, minRect, Scalar(255, 255, 0), 1);

        //获取四个角点
        Point2f tl = minRect.tl(); // Top-Left (左上)
        Point2f br = minRect.br(); // Bottom-Right (右下)
        // 你可以根据 tl 和 br 推算出另外两个角点
        Point2f tr(br.x, tl.y); // Top-Right (右上)
        Point2f bl(tl.x, br.y); // Bottom-Left (左下)

        // 按顺时针顺序存储左上, 右上, 右下, 左下
        rectPoints_new.push_back(tl);
        rectPoints_new.push_back(tr);
        rectPoints_new.push_back(br);
        rectPoints_new.push_back(bl);
#pragma region Debugging
        // imshow("Min Area Rect", img_rect);
        // waitKey(0);
#pragma endregion
        //如果矩形minRect的尺寸大小与模板图像的尺寸大小相差过大，则说明没有正确检测到矩形，返回空矩阵
        if (abs(minRect.width - temp_views.cols) > temp_views.cols * 0.3 || abs(minRect.height - temp_views.rows) > temp_views.rows * 0.3) //0.3必要时可修改*********************************************
        {
            // cout << "Detected rectangle size deviates significantly from template size." << endl;
            //cout << "实际视图检测不完整或检测过多" << endl; //2025-11-30 DMY修改为中文提示
            cout << "批改出错！错误代码：2" << endl; //2025-12-8 DMY修改，统一错误提示格式
            return Mat();                            //返回空矩阵
        }
    }
    else
    {
        // cout << "Not enough intersection points to form a rectangle."<< endl;
        //cout << "视图检测到的交点数过少，无法形成矩形区域" << endl; //2025-11-30 DMY修改为中文提示
        cout << "批改出错！错误代码：3" << endl; //2025-12-8 DMY修改，统一错误提示格式
        return Mat();                            //返回空矩阵
    }

    // 7. 透视变换矫正
    vector<Point2f> srcPoints = {{rectPoints_new[0].x - 2.0f, rectPoints_new[0].y - 2.0f},
                                 {rectPoints_new[1].x + 2.0f, rectPoints_new[1].y - 2.0f},
                                 {rectPoints_new[2].x + 2.0f, rectPoints_new[2].y + 2.0f},
                                 {rectPoints_new[3].x - 2.0f, rectPoints_new[3].y + 2.0f}};
    vector<Point2f> dstPoints = {{0.0f, 0.0f}, {static_cast<float>(temp_views.cols), 0.0f}, {static_cast<float>(temp_views.cols), static_cast<float>(temp_views.rows)}, {0.0f, static_cast<float>(temp_views.rows)}};
    Mat matrix = getPerspectiveTransform(srcPoints, dstPoints);
    Mat result;
    warpPerspective(img_views, result, matrix, Size(temp_views.cols, temp_views.rows));
#pragma region Debugging
    // imshow("Corrected Result", result);
    // imshow("Template Views", temp_views);
    // waitKey(0);
#pragma endregion
    return result;
}
/**
 * @brief 对样本图像的单个视图进行二次矫正和裁剪
 * @param img_views 输入的样本视图图像
 * @param temp_views 输入的模板视图图像（用到的是模板视图图像的尺寸）
 * @param optimalThreshold 输入的最佳阈值
 * @return Mat 矫正和裁剪后的样本视图图像
 * @note 第一次由于是按照图像中线段的延长线交点的最小包围矩形进行切割矫正的，延长线求交点会出现以下这种情况：
 *       有些交点并不在图形的实际边界上，导致第一次矫正后图像边缘会有一些多余的部分存在，因此需要二次矫正
 * @note 2026-1-9: DMY修改该函数，使用findOptimalThreshold函数替代Remove_AuxiliaryLines函数
 */
Mat Views_Divide_Wrap_Twice(const Mat &img_views, const Mat &temp_views, const int &optimalThreshold)
{
#pragma region
    // 1. 去除辅助线
    //Mat img_views_clean = Remove_AuxiliaryLines(img_views);
    // 2. 霍夫直线检测，找出样本中的所有线段
    // Mat Gray, Binary, Dilate;
    // cvtColor(img_views_clean, Gray, COLOR_BGR2GRAY);
    // threshold(Gray, Binary, 200, 255, THRESH_BINARY_INV);
    // Mat kernel = getStructuringElement(MORPH_ELLIPSE, Size(1, 1));
    // dilate(Binary, Dilate, kernel);//2026-1-9 DMY修改为使用findOptimalThreshold函数
#pragma endregion

    // 1. 用合适的阈值二值化图像，去除辅助线
    Mat img_views_gray;
    cvtColor(img_views, img_views_gray, COLOR_BGR2GRAY);
    Mat Binary, Dilate;
    threshold(img_views_gray, Binary, optimalThreshold, 255, THRESH_BINARY_INV);
    morphologyEx(Binary, Dilate, MORPH_OPEN, getStructuringElement(MORPH_ELLIPSE, Size(2, 2)));

    // 2. 霍夫直线检测，找出样本中的所有线段
    vector<Vec4i> Lines;
    HoughLinesP(Dilate, Lines, 1, CV_PI / 180, 30, 25, 5); //检测直线//30，25必要时可修改********************************************

    // 3. 将检测到的直线聚类并拟合，获取精简后的线段
    vector<Vec4i> Merged_lines = mergeLines(Lines, 8.0, 20.0, 200.0); //合并相似线段//8.0，20.0必要时可修改*****************************************
    Mat img_Merged_lines = img_views.clone();
    for (const auto &l : Merged_lines)
    {
        line(img_Merged_lines, Point(l[0], l[1]), Point(l[2], l[3]), Scalar(0, 255, 0), 2, LINE_AA);
    }
#pragma region Debugging
    // imshow("Merged Lines (Green)", img_Merged_lines);
    // waitKey(0);
#pragma endregion

    // 4. 求出拟合后的线段（绿色轮廓）的最小外接矩形
    // a. 创建掩膜，只保留绿色线段部分
    Mat hsv;
    cvtColor(img_Merged_lines, hsv, COLOR_BGR2HSV);
    Scalar lower_green(35, 100, 100); // 绿色的HSV下限
    Scalar upper_green(85, 255, 255); // 绿色的HSV上限
    Mat mask;
    inRange(hsv, lower_green, upper_green, mask);
#pragma region Debugging
    // imshow("Green Mask", mask);
    // waitKey(0);
#pragma endregion
    // b. 找到掩膜中的轮廓
    vector<vector<Point>> contours;
    vector<Vec4i> hierarchy;
    findContours(mask, contours, hierarchy, RETR_EXTERNAL, CHAIN_APPROX_SIMPLE);
    // c. 找到轮廓后，求能把这些轮廓包起来的最小外接矩形
    vector<Point> all_points;
    for (const auto &contour : contours)
    {
        all_points.insert(all_points.end(), contour.begin(), contour.end());
    }
    Rect bounding_rect = boundingRect(all_points);

#pragma region Debugging
    // rectangle(img_Merged_lines, bounding_rect, Scalar(0, 0, 255), 2);
    // imshow("Bounding Rect", img_Merged_lines);
    // waitKey(0);
#pragma endregion

    // 5. 将轮廓的最小外接矩形的角点进行排序
    Mat img_rect = img_views.clone();
    vector<Point2f> rectPoints;
    // a. 获取四个角点
    Point2f tl = bounding_rect.tl(); // Top-Left (左上)
    Point2f br = bounding_rect.br(); // Bottom-Right (右下)
    Point2f tr(br.x, tl.y);          // Top-Right (右上)
    Point2f bl(tl.x, br.y);          // Bottom-Left (左下)
    // b. 按顺时针顺序存储左上, 右上, 右下, 左下
    rectPoints.push_back(tl);
    rectPoints.push_back(tr);
    rectPoints.push_back(br);
    rectPoints.push_back(bl);

    // 6. 透视变换矫正
    vector<Point2f> srcPoints = {{rectPoints[0].x, rectPoints[0].y},
                                 {rectPoints[1].x, rectPoints[1].y},
                                 {rectPoints[2].x, rectPoints[2].y},
                                 {rectPoints[3].x, rectPoints[3].y}};
    vector<Point2f> dstPoints = {{0.0f, 0.0f}, {static_cast<float>(temp_views.cols), 0.0f}, {static_cast<float>(temp_views.cols), static_cast<float>(temp_views.rows)}, {0.0f, static_cast<float>(temp_views.rows)}};
    Mat matrix = getPerspectiveTransform(srcPoints, dstPoints);
    Mat result;
    warpPerspective(img_views, result, matrix, Size(temp_views.cols, temp_views.rows));
#pragma region Debugging
    // imshow("Corrected Result", result);
    // imshow("Template Views", temp_views);
    // waitKey(0);
#pragma endregion
    return result;
}

// 为浮点数比较定义一个很小的容差 (epsilon)
const float EPSILON = 1e-3f;
/**
 * @brief 计算两条直线的交点,跟原来findIntersection相比，增加了对平行线的处理，如果平行则返回false，否则返回true
 * @param p1 直线1的起点
 * @param p2 直线1的终点
 * @param p3 直线2的起点
 * @param p4 直线2的终点
 * @param[out] intersectionPoint 交点坐标
 * @return bool 是否成功找到交点，找到返回true,如果平行则返回false
 */
bool findIntersection_new(const cv::Point2f &p1, const cv::Point2f &p2,
                          const cv::Point2f &p3, const cv::Point2f &p4,
                          cv::Point2f &intersectionPoint)
{
    float A1 = p2.y - p1.y;
    float B1 = p1.x - p2.x;
    float C1 = p2.x * p1.y - p1.x * p2.y;

    float A2 = p4.y - p3.y;
    float B2 = p3.x - p4.x;
    float C2 = p4.x * p3.y - p3.x * p4.y;

    float det = A1 * B2 - A2 * B1;

    // 如果 det 接近 0，则两条线平行或重合
    if (std::abs(det) < EPSILON)
    {
        return false; // 表示未找到交点
    }

    intersectionPoint.x = (B1 * C2 - B2 * C1) / det;
    intersectionPoint.y = (C1 * A2 - C2 * A1) / det;
    return true; // 表示成功找到交点
}

/**
 * @brief 检查一个点是否在线段上
 * @note 此函数假设点 p 已经位于 segStart 和 segEnd 定义的无限长直线上。
 * @param p 要检查的点
 * @param segStart 线段起点
 * @param segEnd 线段终点
 * @return bool 点 p 是否在线段 (segStart, segEnd) 上，是的话返回 true，否则返回 false
 */
bool isPointOnSegment(const cv::Point2f &p, const cv::Point2f &segStart, const cv::Point2f &segEnd)
{
    // 检查点 p 是否在线段 (segStart, segEnd) 的包围盒 (bounding box) 内
    // (我们已经知道 p 在直线上，所以只需要检查它是否在x和y的范围内)
    // 我们使用 EPSILON 来处理浮点数的不精确性

    bool withinX = p.x >= (std::min(segStart.x, segEnd.x) - 0.1f) &&
                   p.x <= (std::max(segStart.x, segEnd.x) + 0.1f); //0.1必要时可以修改****************************************************** */

    bool withinY = p.y >= (std::min(segStart.y, segEnd.y) - 0.1f) &&
                   p.y <= (std::max(segStart.y, segEnd.y) + 0.1f); //0.1必要时可以修改****************************************************** */

    return withinX && withinY;
}

/**
 * @brief 计算两条线段各自延长指定长度后的线段交点
 * @param p1 线段1的起点
 * @param p2 线段1的终点
 * @param p3 线段2的起点
 * @param p4 线段2的终点
 * @param extensionLength 两端各自延长的长度 (例如 10.0)
 * @param[out] intersectionPoint 交点坐标 (仅在返回 true 时有效)
 * @return bool 是否成功找到延长后线段交点,找到返回true,否则返回false (包括平行或交点不在线段上)
 */
bool findExtendedIntersection(const cv::Point2f &p1, const cv::Point2f &p2,
                              const cv::Point2f &p3, const cv::Point2f &p4,
                              float extensionLength,
                              cv::Point2f &intersectionPoint, cv::Mat &debugImage)
{
    // 1. 计算延长后的线段1 (p1_ext, p2_ext)
    cv::Point2f v1 = p2 - p1;
    float mag1 = cv::norm(v1); // 向量 v1 的长度
    if (mag1 < EPSILON)
    { // 线段长度为0
        return false;
    }
    cv::Point2f unit_v1 = v1 / mag1;                     // v1 的单位向量 (方向)
    cv::Point2f p1_ext = p1 - unit_v1 * extensionLength; // p1 向反方向延长
    cv::Point2f p2_ext = p2 + unit_v1 * extensionLength; // p2 向正方向延长

    /*调试用 */
    // line(debugImage, p1_ext, p2_ext, Scalar(0, 255, 255), 1, LINE_AA); // 绘制延长后的线段1
    /*调试用*/

    // 2. 计算延长后的线段2 (p3_ext, p4_ext)
    cv::Point2f v2 = p4 - p3;
    float mag2 = cv::norm(v2); // 向量 v2 的长度
    if (mag2 < EPSILON)
    { // 线段长度为0
        return false;
    }
    cv::Point2f unit_v2 = v2 / mag2;                     // v2 的单位向量 (方向)
    cv::Point2f p3_ext = p3 - unit_v2 * extensionLength; // p3 向反方向延长
    cv::Point2f p4_ext = p4 + unit_v2 * extensionLength; // p4 向正方向延长

    /*调试用*/
    // line(debugImage, p3_ext, p4_ext, Scalar(255, 0, 255), 1, LINE_AA); // 绘制延长后的线段2
    // imshow("Debug Image with Extended Lines", debugImage);
    // waitKey(0);
    /*调试用*/

    // 3. 计算延长后线段所在 *直线* 的交点
    cv::Point2f tempIntersection;
    bool linesIntersect = findIntersection_new(p1_ext, p2_ext, p3_ext, p4_ext, tempIntersection);
    if (!linesIntersect)
    {
        // 直线平行，线段自然不相交
        return false;
    }

    // 4. (关键步骤) 检查该交点是否在 *两条* 延长后的 *线段* 上
    bool onSegment1 = isPointOnSegment(tempIntersection, p1_ext, p2_ext);
    bool onSegment2 = isPointOnSegment(tempIntersection, p3_ext, p4_ext);

    if (onSegment1 && onSegment2)
    {
        // 只有当交点同时在两条线段上时，才是有效交点
        intersectionPoint = tempIntersection;
        return true;
    }

    // 直线相交，但交点不在某条（或两条）线段上
    return false;
}
/**
 * @brief 对样本视图进行矫正，并根据模板视图标记缺失和多余区域
 * @param sample_views 输入的样本视图图像
 * @param temp_views 输入的模板视图图像
 * @return Mat 矫正并标记后的样本视图图像
 */
Mat get_correct_result(const Mat &sample_views, const Mat &temp_views, int &sample_evaluate_area, int &temp_blue_area)
{
    // 1. 检测模板视图中的蓝色区域
    Mat temp_views_hsv;
    cvtColor(temp_views, temp_views_hsv, COLOR_BGR2HSV);
    Scalar lower_blue(100, 43, 46);
    Scalar upper_blue(124, 255, 255);
    Mat temp_views_mask, temp_views_mask_erode;
    inRange(temp_views_hsv, lower_blue, upper_blue, temp_views_mask);
    erode(temp_views_mask, temp_views_mask_erode, getStructuringElement(MORPH_ELLIPSE, Size(4, 4)));
#pragma region Debugging
    // imshow("temp_views_mask", temp_views_mask_erode);
    // waitKey(0);
#pragma endregion

    // 2. 计算蓝色像素点的数量
    temp_blue_area = countNonZero(temp_views_mask_erode);
    //cout << "temp_blue_area:" << temp_blue_area << endl;

    // 3. 提取模板视图中的蓝色区域,temp_views中原来蓝色区域为黑色，非蓝色区域为白色，temp_views_blue就是处理后的结果
    Mat temp_views_blue;                           //只保留模板视图中的蓝色区域
    bitwise_not(temp_views_mask, temp_views_blue); //反色，变成非蓝色区域为白色，蓝色区域为黑色
    cvtColor(temp_views_blue, temp_views_blue, COLOR_GRAY2BGR);
#pragma region Debugging
    // imshow("temp_views_blue", temp_views_blue);
    // waitKey(0);
#pragma endregion

    // 4. 获取样本视图的切割、矫正结果
    int optimalThreshold;
    Mat result = Views_Divide_Wrap(sample_views, temp_views, optimalThreshold);
    if (result.empty())
    {
        //cout << "样本视图矫正失败！" << endl;//2025-11-30 DMY注释掉该行代码，改为在Views_Divide_Wrap内进行提示
        return Mat(); //返回空矩阵
    }
    Mat result_twice = Views_Divide_Wrap_Twice(result, temp_views, optimalThreshold);

    // 5. 根据模板视图中的蓝色区域，标记样本视图中的多画线和漏画线
    sample_evaluate_area = 0;
    if (temp_blue_area > 20) //如果模板视图中有蓝色区域
    {
        vector<vector<Point>> contours_lack, contours_excess;
        int ExcessArea = Subtract_Excess_new(temp_views, result_twice, contours_excess);
        int LackArea = Subtract_Lack_new(temp_views_blue, result_twice, contours_lack);
        drawContours(result_twice, contours_excess, -1, Scalar(0, 255, 0), 1);
        drawContours(result_twice, contours_lack, -1, Scalar(0, 0, 255), 1);
        sample_evaluate_area = ExcessArea * 0.2 + LackArea * 0.8;
        if (sample_evaluate_area > temp_blue_area)
        {
            sample_evaluate_area = LackArea;
        }
    }
    return result_twice;
}
/**
 * @brief 从样本图像中减去模板图像，得到多画线部分
 * @param formwork 模板图像
 * @param sample 样本图像
 * @return PixelCount_excess 多画线的像素值
 */
int Subtract_Excess_new(const Mat &formwork, const Mat &sample, vector<vector<Point>> &contours_excess)
{
    // 1. 模板的 灰度+二值化（用较高的阈值保留粗线，过滤掉细线）
    Mat formwork_gray, formwork_binary, sample_gray, sample_binary;
    cvtColor(formwork, formwork_gray, COLOR_BGR2GRAY);
    bitwise_not(formwork_gray, formwork_binary);

    // 2. 样本的 灰度+二值化（用较高的阈值保留粗线，过滤掉细线）
    //Mat sample_clean = Remove_AuxiliaryLines(sample); //去除样本图像中的辅助线条
    cvtColor(sample, sample_gray, COLOR_BGR2GRAY);
    threshold(sample_gray, sample_binary, 140, 255, THRESH_BINARY_INV);
    //经过上一步的辅助线去除，图像已经变成了二值化图像而非灰度图，所以这里的阈值调节应该不起作用
    morphologyEx(sample_binary, sample_binary, MORPH_OPEN, getStructuringElement(MORPH_ELLIPSE, Size(3, 3))); // 开运算去噪，也是为了去除辅助线

#pragma region Debugging
    // imshow("sample_binary_excess", sample_binary); // 显示样本二值化图像
    // waitKey(0);
#pragma endregion

    // 3. 确保图像尺寸一致
    resize(sample_binary, sample_binary, formwork_binary.size());

    // 4. 确保通道数一致，都转为灰度图（1通道）
    if (sample_binary.channels() == 3)
        cvtColor(sample_binary, sample_binary, COLOR_BGR2GRAY);
    if (formwork_binary.channels() == 3)
        cvtColor(formwork_binary, formwork_binary, COLOR_BGR2GRAY);

    // 5. 确保类型一致
    if (sample_binary.type() != formwork_binary.type())
        sample_binary.convertTo(sample_binary, formwork_binary.type());

    // 6. 样本图像进行形态学处理，使线条整体变细，便于后续减法操作
    Mat sample_binary_ero;
    erode(sample_binary, sample_binary_ero, getStructuringElement(MORPH_RECT, Size(3, 3)));         // 腐蚀操作，去除细线
    dilate(sample_binary_ero, sample_binary_ero, getStructuringElement(MORPH_ELLIPSE, Size(1, 1))); // 膨胀操作，恢复线条粗细
#pragma region Debugging
    // imshow("sample_binary_ero", sample_binary_ero);
    // waitKey(0);
#pragma endregion

    // 7. 模板图像进行膨胀
    Mat formwork_binary_dil;
    GaussianBlur(formwork_binary, formwork_binary_dil, Size(3, 3), 3, 0); // 高斯模糊去噪
    Canny(formwork_binary_dil, formwork_binary_dil, 50, 150);             // Canny边缘检测
    Mat kernel = getStructuringElement(MORPH_ELLIPSE, Size(17, 17));      // 定义形态学操作的结构元素//15,15必要时可修改************************************************* */
    dilate(formwork_binary_dil, formwork_binary_dil, kernel);             // 膨胀操作
#pragma region Debugging
    // imshow("formwork_binary_dil", formwork_binary_dil); // 显示形态学操作后的图像
    // waitKey(0);
#pragma endregion

    // 8. 图像相减
    Mat result_first;
    subtract(sample_binary_ero, formwork_binary_dil, result_first);

    // 9. 去除多画线图的结果噪声
    threshold(result_first, result_first, 80, 255, THRESH_BINARY);
    /*与上面第二步同理，result_first已经是二值化图像，这里的阈值调节应该也不起作用。
    如果想去噪，可能用形态学开运算会好一些。
    但是它能够让轮廓变得更实、更清晰，后面绘制轮廓不会出现空心，所以这里不能去掉。
    而后续添加形态学开运算，如果核为（1，1）的话作用不大，如果为（3，3）的话会将大部分结果都给去掉，所以先不做形态学开运算*/
    //morphologyEx(result_first, result_first, MORPH_OPEN, getStructuringElement(MORPH_ELLIPSE, Size(1, 1))); // 尝试开运算去噪
#pragma region Debugging
    // imshow("First Subtract Excess", result_first);
    // waitKey(0);
#pragma endregion
    int PixelCount_excess = countNonZero(result_first);

    // 10. 查找轮廓
    vector<Vec4i> hierarchy;
    findContours(result_first, contours_excess, hierarchy, RETR_EXTERNAL, CHAIN_APPROX_SIMPLE);

    return PixelCount_excess;
}
/**
 * @brief 从模板图像中减去样本图像，得到漏画线部分
 * @param formwork 模板图像
 * @param sample 样本图像
 */
int Subtract_Lack_new(const Mat &formwork, const Mat &sample, vector<vector<Point>> &contours_lack)
{
    // 1. 模板的 灰度+二值化（用较高的阈值保留粗线，过滤掉细线）
    Mat formwork_gray, formwork_binary, sample_gray, sample_binary;
    cvtColor(formwork, formwork_gray, COLOR_BGR2GRAY);
    bitwise_not(formwork_gray, formwork_binary);
    //这里不用threshold，因为threshiold会处理细线，导致模板的线条变细，导致第二次减法后的结果不准确，具体见文档说明
    //threshold(formwork_gray, formwork_binary, 50, 255, THRESH_BINARY_INV);

    // 2. 样本的 灰度+二值化（用较高的阈值保留粗线，过滤掉细线）
    //Mat sample_clean = Remove_AuxiliaryLines(sample); //去除样本图像中的辅助线条
    cvtColor(sample, sample_gray, COLOR_BGR2GRAY);
    threshold(sample_gray, sample_binary, 140, 255, THRESH_BINARY_INV);                                       //经过上一步的辅助线去除，图像已经变成了二值化图像而非灰度图，所以这里的阈值调节应该不起作用
    morphologyEx(sample_binary, sample_binary, MORPH_OPEN, getStructuringElement(MORPH_ELLIPSE, Size(3, 3))); // 开运算去噪，也是为了去除辅助线
#pragma region Debugging
    // imshow("sample_binary_lack", sample_binary); // 显示样本二值化图像
    // waitKey(0);
#pragma endregion

    // 3. 确保图像尺寸一致
    resize(sample_binary, sample_binary, formwork_binary.size());

    // 4. 确保通道数一致，都转为灰度图（1通道）
    if (sample_binary.channels() == 3)
        cvtColor(sample_binary, sample_binary, COLOR_BGR2GRAY);
    if (formwork_binary.channels() == 3)
        cvtColor(formwork_binary, formwork_binary, COLOR_BGR2GRAY);

    // 5. 确保类型一致
    if (sample_binary.type() != formwork_binary.type())
        sample_binary.convertTo(sample_binary, formwork_binary.type());

    // 6. 模板图像进行形态学处理，使线条整体变细，便于后续减法操作
    Mat formwork_binary_ero;
    erode(formwork_binary, formwork_binary_ero, getStructuringElement(MORPH_RECT, Size(3, 3)));         // 腐蚀操作，去除细线
    dilate(formwork_binary_ero, formwork_binary_ero, getStructuringElement(MORPH_ELLIPSE, Size(1, 1))); // 膨胀操作，恢复线条粗细
#pragma region Debugging
    // imshow("formwork_binary_ero", formwork_binary_ero);
    // waitKey(0);
#pragma endregion

    // 7.样本图像进行膨胀()
    Mat sample_binary_dil;
    Mat kernel = getStructuringElement(MORPH_ELLIPSE, Size(11, 11)); // 定义形态学操作的结构元素//15,15必要时可修改************************************************* */
    dilate(sample_binary, sample_binary_dil, kernel);                // 膨胀操作
#pragma region Debugging
    // imshow("sample_binary_dil", sample_binary_dil);
    // waitKey(0);
#pragma endregion

    // 8. 图像相减
    Mat result_first;
    subtract(formwork_binary_ero, sample_binary_dil, result_first);

    // 9. 去除漏画线结果图的噪声
    threshold(result_first, result_first, 80, 255, THRESH_BINARY);
    /*与上面第二步同理，result_first已经是二值化图像，这里的阈值调节应该也不起作用。
    如果想去噪，可能用形态学开运算会好一些。
    但是它能够让轮廓变得更实、更清晰，后面绘制轮廓不会出现空心，所以这里不能去掉。
    而后续添加形态学开运算，如果核为（1，1）的话作用不大，如果为（3，3）的话会将大部分结果都给去掉，所以先不做形态学开运算*/
    //morphologyEx(result_first, result_first, MORPH_OPEN, getStructuringElement(MORPH_CROSS, Size(1, 1))); // 尝试开运算去噪
#pragma region Debugging
    // imshow("First Subtract Lack", result_first);
    // waitKey(0);
#pragma endregion
    int PixelCount_lack = countNonZero(result_first);

    // 10. 查找轮廓
    vector<Vec4i> hierarchy;
    findContours(result_first, contours_lack, hierarchy, RETR_EXTERNAL, CHAIN_APPROX_SIMPLE);
    return PixelCount_lack;
}

Mat concat(const Mat &img1, const Mat &img2, const Mat &img3, int padding)
{
    // 计算布局后的宽高
    int left_col_w = std::max(img1.cols, img3.cols); // 左列最大宽度
    int right_col_w = img2.cols;                     // 右上宽度

    int total_w = left_col_w + padding + right_col_w;
    int total_h = img1.rows + padding + img3.rows;

    // 输出画布（白色背景）
    Mat canvas(total_h, total_w, img1.type(), Scalar(255, 255, 255));

    // ROI 位置
    Rect roi1(0, 0, img1.cols, img1.rows);                    // 左上
    Rect roi2(left_col_w + padding, 0, img2.cols, img2.rows); // 右上
    Rect roi3(0, img1.rows + padding, img3.cols, img3.rows);  // 左下

    // 拷贝到画布
    img1.copyTo(canvas(roi1));
    img2.copyTo(canvas(roi2));
    img3.copyTo(canvas(roi3));

    return canvas;
}
/* --------------------------------------------------------new function---------------------------------------------------------------------*/